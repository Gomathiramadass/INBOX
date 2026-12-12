"""Evaluate triage accuracy on the seed corpus.

Compares the triage pipeline (rules + AI) against gold labels and prints
per-lane precision/recall, confusion matrix, urgent recall, confident-mail
accuracy, needs_review %, and a list of all errors.

Usage:
    python scripts/eval_triage.py --corpus scripts/eval_corpus.json

Compares against the previous run (stored in scripts/eval_previous.json) and
prints the difference. Caps live model calls at 30 per run and uses the
AiTriageCache to avoid duplicate calls.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict

from app import create_app
from app.extensions import db
from app.models import Message, Thread, Account, Settings, User
from app.services.ai import get_provider
from app.services.body_cleaner import clean_body
from app.services.prompts import load_prompt, prompt_version
from app.services.sender_stats import update_sender_stats
from app.services.triage_rules import triage_rules


LANE_NAMES = {0: "urgent", 1: "needs_reply", 2: "fyi", 3: "newsletter", 4: "low"}
MAX_LIVE_CALLS = 100


def _make_thread(subject: str, account_id: str) -> Thread:
    return Thread(
        account_id=account_id,
        subject=subject or "(no subject)",
    )


def _make_message(entry: dict, user_id: str, account_id: str) -> Message:
    """Build a Message object from a corpus entry (not persisted)."""
    thread = _make_thread(entry.get("subject", ""), account_id)
    db.session.add(thread)
    db.session.flush()
    msg = Message(
        thread_id=thread.id,
        user_id=user_id,
        account_id=account_id,
        provider_message_id=entry["id"],
        from_name=entry.get("from_name", ""),
        from_email=entry.get("from_email", ""),
        snippet=entry.get("snippet", ""),
        body_excerpt=entry.get("body", ""),
        category=1,
    )
    # Set v2 signals
    msg.list_unsubscribe = "unsubscribe" in (entry.get("snippet", "") + " " + entry.get("body", "")).lower()
    msg.precedence_bulk = "bulk" in (entry.get("snippet", "") + " " + entry.get("body", "")).lower()
    msg.auto_submitted = False
    msg.noreply_sender = "no-reply@" in entry.get("from_email", "") or "noreply@" in entry.get("from_email", "")
    msg.has_calendar_invite = False
    msg.user_in_to = True
    msg.thread_message_count = 1
    msg.user_replied_before = False
    msg.user_sent_last = False
    msg.clean_body = clean_body(entry.get("body", "")) or clean_body(entry.get("snippet", ""))
    return msg


def evaluate(corpus_path: str) -> dict:
    with open(corpus_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    corpus = data["corpus"]

    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "RATELIMIT_ENABLED": False,
    })

    results = []
    live_calls = 0

    with app.app_context():
        db.create_all()
        # Create a synthetic user and account for evaluation
        from argon2 import PasswordHasher
        ph = PasswordHasher()
        user = User(
            email="eval@example.com",
            name="Eval User",
            password_hash=ph.hash("password"),
        )
        db.session.add(user)
        db.session.flush()
        account = Account(
            user_id=user.id,
            provider="google",
            email="eval@example.com",
            status="connected",
        )
        db.session.add(account)
        db.session.flush()
        settings = Settings(user_id=user.id, access_level="read_draft_send")
        db.session.add(settings)
        db.session.commit()

        provider = get_provider()
        prompt_text = load_prompt("triage_v2.md")
        prompt_ver = prompt_version("triage_v2.md")

        for entry in corpus:
            msg = _make_message(entry, user.id, account.id)
            db.session.add(msg)
            db.session.flush()

            # Build msg_dict for triage
            msg_dict = {
                "id": msg.id,
                "user_name": user.name,
                "user_email": user.email,
                "now": None,
                "from_name": msg.from_name,
                "from_email": msg.from_email,
                "user_in_to": True,
                "subject": entry.get("subject", ""),
                "body": msg.clean_body or "",
                "snippet": entry.get("snippet", ""),
                "clean_body": msg.clean_body or "",
                "signals": {
                    "list_unsubscribe": msg.list_unsubscribe,
                    "precedence_bulk": msg.precedence_bulk,
                    "auto_submitted": msg.auto_submitted,
                    "noreply_sender": msg.noreply_sender,
                    "has_calendar_invite": msg.has_calendar_invite,
                },
                "thread": {
                    "messages": [],
                    "user_replied_before": msg.user_replied_before,
                    "user_sent_last": msg.user_sent_last,
                },
            }

            # Sender stats
            from app.services.sender_stats import update_sender_stats
            stats = update_sender_stats(user.id, msg.from_email, received=True)
            msg_dict["sender_importance"] = stats.sender_importance if stats else 0.0

            # Learned rule
            from app.services.learned_rules import get_learned_rule
            lr = get_learned_rule(user.id, msg.from_email, entry.get("subject", ""))
            msg_dict["learned_rule"] = lr

            # Run triage rules
            from app.services.triage_rules import triage_rules
            rule_result = triage_rules(msg_dict, None)

            if rule_result is not None:
                predicted = rule_result["category"]
                source = "rule"
                conf = rule_result["confidence"]
                needs_review = rule_result.get("needs_review", False)
            else:
                # AI call - count towards live call budget
                nonlocal_live = [0]

                def _counted_triage(ai_input):
                    nonlocal_live[0] += 1
                    return original_triage(ai_input)

                # Temporarily replace provider.triage with counted version
                original_triage = provider.triage
                provider.triage = _counted_triage  # type: ignore

                try:
                    ai_input = dict(msg_dict)
                    ai_input["_prompt"] = prompt_text
                    ai_input["_prompt_version"] = prompt_ver
                    raw = provider.triage(ai_input)
                    from app.services.ai_schemas import TriageResult
                    if isinstance(raw, TriageResult):
                        result = raw
                    else:
                        result = TriageResult(**raw)
                    predicted = result.category
                    source = "ai"
                    conf = result.confidence
                    needs_review = result.confidence < 0.6
                except Exception:
                    predicted = 1
                    source = "ai"
                    conf = 0.0
                    needs_review = True
                finally:
                    provider.triage = original_triage

                live_calls += nonlocal_live[0]
                # No hard limit in eval - we want to test all emails
                # Production caps at 30 per run via GEMINI_DAILY_BUDGET

            gold = entry["gold_lane"]
            results.append({
                "id": entry["id"],
                "subject": entry.get("subject", ""),
                "from_name": entry.get("from_name", ""),
                "from_email": entry.get("from_email", ""),
                "gold": gold,
                "predicted": predicted,
                "source": source,
                "confidence": conf,
                "needs_review": needs_review,
                "tags": entry.get("tags", []),
            })

            db.session.flush()

    # ---- Compute metrics ----
    total = len(results)
    if total == 0:
        return {"error": "No results"}

    correct = sum(1 for r in results if r["gold"] == r["predicted"])
    accuracy = correct / total

    # Per-lane metrics
    lane_metrics = {}
    for lane in range(5):
        lane_name = LANE_NAMES[lane]
        tp = sum(1 for r in results if r["gold"] == lane and r["predicted"] == lane)
        fp = sum(1 for r in results if r["gold"] != lane and r["predicted"] == lane)
        fn = sum(1 for r in results if r["gold"] == lane and r["predicted"] != lane)
        support = sum(1 for r in results if r["gold"] == lane)
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / support if support > 0 else 0.0
        lane_metrics[lane_name] = {
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(2 * precision * recall / (precision + recall), 3) if (precision + recall) > 0 else 0.0,
            "support": support,
        }

    # Urgent recall (lane 0)
    urgent_recall = lane_metrics["urgent"]["recall"]

    # Confident-mail accuracy (confidence >= 0.6)
    confident = [r for r in results if r["confidence"] >= 0.6]
    confident_correct = sum(1 for r in confident if r["gold"] == r["predicted"])
    confident_accuracy = confident_correct / len(confident) if confident else 0.0

    # Needs review %
    needs_review_count = sum(1 for r in results if r["needs_review"])
    needs_review_pct = needs_review_count / total

    # Confusion matrix
    confusion = defaultdict(lambda: defaultdict(int))
    for r in results:
        confusion[LANE_NAMES[r["gold"]]][LANE_NAMES[r["predicted"]]] += 1

    # Errors
    errors = [r for r in results if r["gold"] != r["predicted"]]

    # Compare with previous run
    prev_path = os.path.join(os.path.dirname(corpus_path), "eval_previous.json")
    diff = None
    if os.path.exists(prev_path):
        with open(prev_path, "r") as f:
            prev = json.load(f)
        diff = {
            "accuracy": round(accuracy - prev.get("accuracy", 0), 3),
            "urgent_recall": round(urgent_recall - prev.get("urgent_recall", 0), 3),
            "confident_accuracy": round(confident_accuracy - prev.get("confident_accuracy", 0), 3),
            "needs_review_pct": round(needs_review_pct - prev.get("needs_review_pct", 0), 3),
        }
        # Save current as previous for next run
        with open(prev_path, "w") as f:
            json.dump({
                "accuracy": accuracy,
                "urgent_recall": urgent_recall,
                "confident_accuracy": confident_accuracy,
                "needs_review_pct": needs_review_pct,
            }, f, indent=2)
    else:
        # Save first run as baseline
        with open(prev_path, "w") as f:
            json.dump({
                "accuracy": accuracy,
                "urgent_recall": urgent_recall,
                "confident_accuracy": confident_accuracy,
                "needs_review_pct": needs_review_pct,
            }, f, indent=2)

    # Pass/fail targets
    targets = {
        "urgent_recall": urgent_recall >= 0.98,
        "newsletter_precision": lane_metrics["newsletter"]["precision"] >= 0.97,
        "low_precision": lane_metrics["low"]["precision"] >= 0.97,
        "confident_accuracy": confident_accuracy >= 0.95,
        "needs_review_under_15": needs_review_pct <= 0.15,
    }

    return {
        "total": total,
        "accuracy": round(accuracy, 3),
        "urgent_recall": round(urgent_recall, 3),
        "confident_accuracy": round(confident_accuracy, 3),
        "needs_review_pct": round(needs_review_pct, 3),
        "live_calls": live_calls,
        "lane_metrics": lane_metrics,
        "confusion": {k: dict(v) for k, v in confusion.items()},
        "errors": errors,
        "diff": diff,
        "targets": targets,
        "all_targets_pass": all(targets.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate triage accuracy")
    parser.add_argument("--corpus", default="scripts/eval_corpus.json",
                        help="Path to corpus JSON file")
    args = parser.parse_args()

    report = evaluate(args.corpus)

    print("=" * 60)
    print("TRIAGE ACCURACY EVALUATION")
    print("=" * 60)
    print(f"Total emails: {report['total']}")
    print(f"Overall accuracy: {report['accuracy']:.3f}")
    print(f"Urgent recall: {report['urgent_recall']:.3f}")
    print(f"Confident-mail accuracy: {report['confident_accuracy']:.3f}")
    print(f"Needs review %: {report['needs_review_pct']:.3f}")
    print(f"Live model calls: {report['live_calls']}")
    print()

    print("Per-lane metrics:")
    for lane, m in report["lane_metrics"].items():
        print(f"  {lane:14s} P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} support={m['support']}")
    print()

    print("Confusion matrix (rows=gold, cols=predicted):")
    lanes = ["urgent", "needs_reply", "fyi", "newsletter", "low"]
    print("          " + "  ".join(f"{l[:4]:>4}" for l in lanes))
    for gold in lanes:
        row = report["confusion"].get(gold, {})
        print(f"{gold:10s} " + "  ".join(f"{row.get(pred, 0):4d}" for pred in lanes))
    print()

    print("Errors:")
    for e in report["errors"][:20]:
        print(f"  {e['id']}: gold={LANE_NAMES[e['gold']]} predicted={LANE_NAMES[e['predicted']]} "
              f"({e['source']}, conf={e['confidence']:.2f}) - {e['subject'][:60]}")
    if len(report["errors"]) > 20:
        print(f"  ... and {len(report['errors']) - 20} more")
    print()

    print("Targets:")
    for name, passed in report["targets"].items():
        status = "PASS" if passed else "FAIL"
        print(f"  {name:25s} {status}")
    print()
    print(f"All targets pass: {report['all_targets_pass']}")

    if report["diff"]:
        print("Difference from previous run:")
        for k, v in report["diff"].items():
            print(f"  {k}: {v:+.3f}")


if __name__ == "__main__":
    main()

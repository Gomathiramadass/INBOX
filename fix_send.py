with open('C:\\INBOX\\backend\\app\\jobs\\send.py', 'r', encoding='utf-8') as f:
    content = f.read()

old = '''        if sent_via_gmail:
            draft.status = "sent"
            db.session.add(draft)
            # Create a new message record for the sent reply so it appears in
            # the inbox with direction="sent" (distinct from the original
            # received message). Only create one if we don't already have a
            # sent message for this draft.
            if message and message.account_id:
                existing_sent = db.session.query(Message).filter(
                    Message.account_id == message.account_id,
                    Message.user_id == draft.user_id,
                    Message.thread_id == message.thread_id,
                    Message.direction == "sent",
                    Message.from_email == message.from_email,
                ).first()
                if not existing_sent:
                    user = db.session.get(User, draft.user_id)
                    sent_message = Message(
                        thread_id=message.thread_id,
                        user_id=draft.user_id,
                        account_id=message.account_id,
                        provider_message_id=None,
                        from_name=user.name if user else "You",
                        from_email=user.email if user else "",
                        snippet=body[:1000] if body else "",
                        body_text=body,
                        received_at=datetime.now(timezone.utc),
                        archived=False,
                        direction="sent",
                    )
                    db.session.add(sent_message)
                    db.session.flush()
                action_detail = f"Sent reply via Gmail to {message.from_name if message else 'unknown'} (draft {draft.id})"
        else:
            outbox = Outbox(
                user_id=draft.user_id,
                draft_id=draft.id,
                to=to,
                subject=subject,
                body=body,
            )
            db.session.add(outbox)
            draft.status = "sent"
            db.session.add(draft)
            # Also create a message record for the outbox send (direction="sent")
            if message and message.account_id:
                existing_sent = db.session.query(Message).filter(
                    Message.account_id == message.account_id,
                    Message.user_id == draft.user_id,
                    Message.thread_id == message.thread_id,
                    Message.direction == "sent",
                    Message.from_email == message.from_email,
                ).first()
                if not existing_sent:
                    user = db.session.get(User, draft.user_id)
                    sent_message = Message(
                        thread_id=message.thread_id,
                        user_id=draft.user_id,
                        account_id=message.account_id,
                        provider_message_id=None,
                        from_name=user.name if user else "You",
                        from_email=user.email if user else "",
                        snippet=body[:1000] if body else "",
                        body_text=body,
                        received_at=datetime.now(timezone.utc),
                        archived=False,
                        direction="sent",
                    )
                    db.session.add(sent_message)
                    db.session.flush()
            action_detail = f"Sent reply to {message.from_name if message else 'unknown'} (draft {draft.id})"'''

new = '''        if sent_via_gmail:
            draft.status = "sent"
            db.session.add(draft)
            # Create a new message record for the sent reply so it appears in
            # the inbox with direction="sent" (distinct from the original
            # received message).
            if message and message.account_id:
                existing_sent = db.session.query(Message).filter(
                    Message.account_id == message.account_id,
                    Message.user_id == draft.user_id,
                    Message.thread_id == message.thread_id,
                    Message.direction == "sent",
                    Message.from_email == message.from_email,
                ).first()
                if not existing_sent:
                    user = db.session.get(User, draft.user_id)
                    sent_message = Message(
                        thread_id=message.thread_id,
                        user_id=draft.user_id,
                        account_id=message.account_id,
                        provider_message_id=None,
                        from_name=user.name if user else "You",
                        from_email=user.email if user else "",
                        snippet=body[:1000] if body else "",
                        body_text=body,
                        received_at=datetime.now(timezone.utc),
                        archived=False,
                        direction="sent",
                    )
                    db.session.add(sent_message)
                    db.session.flush()
            action_detail = f"Sent reply via Gmail to {message.from_name if message else 'unknown'} (draft {draft.id})"
        else:
            outbox = Outbox(
                user_id=draft.user_id,
                draft_id=draft.id,
                to=to,
                subject=subject,
                body=body,
            )
            db.session.add(outbox)
            draft.status = "sent"
            db.session.add(draft)
            action_detail = f"Sent reply to {message.from_name if message else 'unknown'} (draft {draft.id})"'''

if old in content:
    content = content.replace(old, new)
    with open('C:\\INBOX\\backend\\app\\jobs\\send.py', 'w', encoding='utf-8') as f:
        f.write(content)
    print('Replacement successful')
else:
    print('Pattern not found')

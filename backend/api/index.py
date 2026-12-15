"""Vercel serverless entry point for InboxPilot Flask app."""
from wsgi import app

# Vercel serverless function handler
handler = app

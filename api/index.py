"""
Vercel's entry point.

Vercel runs Python as serverless functions: it looks in api/ for a module
exposing a WSGI app named `app`, and vercel.json sends every URL here. The
app itself is the same one `runserver` uses (config/wsgi.py), so nothing about
Django changes on Vercel.
"""

from config.wsgi import application

app = application

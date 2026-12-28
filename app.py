import os
from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)

HOME_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Hello World</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 480px; margin: 4rem auto; padding: 0 1rem; }
    form { display: flex; gap: 0.5rem; margin-top: 1rem; }
    input { flex: 1; padding: 0.5rem 0.75rem; font-size: 1rem; }
    button { padding: 0.5rem 1rem; font-size: 1rem; cursor: pointer; }
  </style>
</head>
<body>
  <h1>Hello, {{ name }}!</h1>
  <form method="post" action="/">
    <input type="text" name="name" placeholder="Enter your name..." value="{{ raw_input }}" required />
    <button type="submit">Say Hello</button>
  </form>
</body>
</html>
"""


@app.route("/", methods=["GET", "POST"])
def hello_world():
    """Greet the user with optional form or query input."""
    raw = (
        request.form.get("name")
        if request.method == "POST"
        else request.args.get("name", "")
    )
    cleaned = (raw or "").strip()
    display_name = cleaned or "World"
    return render_template_string(HOME_HTML, name=display_name, raw_input=cleaned)


@app.get("/healthz")
def healthz():
    """Health check endpoint for Render."""
    return jsonify(status="ok"), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

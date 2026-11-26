"""Chitrakatha web server. Start with:  python app.py"""
import os
import re
import secrets
import time
from collections import defaultdict
from functools import wraps

from dotenv import load_dotenv

load_dotenv()

from flask import Flask, Response, jsonify, request, session  # noqa: E402
from werkzeug.exceptions import HTTPException  # noqa: E402
from werkzeug.middleware.proxy_fix import ProxyFix  # noqa: E402

import auth  # noqa: E402
import books  # noqa: E402
import db  # noqa: E402
import sources  # noqa: E402
import titles  # noqa: E402
from auth import Problem, current_user, is_admin  # noqa: E402

app = Flask(__name__, static_folder="static")
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),  # random key signs everyone out on restart
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("HTTPS") == "1",
    MAX_CONTENT_LENGTH=16 * 1024,
)
if os.getenv("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
db.init()
app.register_blueprint(auth.bp)
app.teardown_appcontext(db.close)


# ---------- helpers ----------
def signed_in(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            raise Problem("Please log in first.", 401)
        return view(user, *args, **kwargs)
    return wrapper


def admin_only(view):
    @wraps(view)
    @signed_in
    def wrapper(user, *args, **kwargs):
        if not is_admin(user):
            raise Problem("Moderators only.", 403)
        return view(*args, **kwargs)
    return wrapper


_writes = defaultdict(list)


@app.before_request
def guard_writes():
    if request.method not in ("POST", "PUT", "DELETE"):
        return
    # A JSON content type cannot be sent cross-site without permission, which blocks forged requests.
    if not request.is_json:
        raise Problem("Send JSON.", 415)
    now = time.time()
    recent = [t for t in _writes[request.remote_addr] if now - t < 60]
    if len(recent) >= 30:
        raise Problem("Too many changes. Please wait a minute.", 429)
    _writes[request.remote_addr] = [*recent, now]


@app.after_request
def security_headers(res):
    res.headers.update({
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Cross-Origin-Opener-Policy": "same-origin-allow-popups",
        "Content-Security-Policy": (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
            "script-src 'self' https://accounts.google.com/gsi/client; "
            "frame-src https://accounts.google.com/gsi/; "
            "connect-src 'self' https://accounts.google.com/gsi/; "
            "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style"),
    })
    return res


@app.errorhandler(Exception)
def handle(err):
    if isinstance(err, Problem):
        return jsonify(error=str(err)), err.status
    if isinstance(err, sources.SetupError):
        return jsonify(error=str(err)), 503
    if isinstance(err, sources.UpstreamError):
        app.logger.warning("%s", err)
        if err.status == 401:
            return jsonify(error="TMDB rejected the key. Check TMDB_API_KEY in .env."), 502
        if err.status == 404:
            return jsonify(error="Title not found."), 404
        return jsonify(error="Could not reach the movie database. Please try again. "
                             "(Some Indian networks block TMDB: see README.)"), 502
    if isinstance(err, HTTPException):
        return jsonify(error=err.description), err.code
    app.logger.exception("Unexpected error")
    return jsonify(error="Something went wrong on our side."), 500


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise Problem("Invalid request.")
    return data


def text(value, limit):
    return str(value or "").strip()[:limit]


def with_books(items):
    """Add the source book to titles we know are adaptations. Others get nothing."""
    known = books.origins(db.rows("SELECT book, type, tmdb_id AS id FROM suggestions WHERE status = 'approved'"))
    for item in items:
        name = known.get((item["type"], item.get("id") if "tmdbId" not in item else item["tmdbId"]))
        if name:
            item.setdefault("book", name)
    return items


def arg_kind(default):
    kind = request.args.get("type")
    return kind if kind in ("movie", "tv") else default


def arg_lang():
    lang = request.args.get("lang", "")
    return lang if lang in titles.LANGUAGES else ""


def arg_providers():
    return [int(p) for p in request.args.get("providers", "").split(",") if re.fullmatch(r"\d{1,6}", p)][:15]


def title_ref(data):
    kind, tmdb_id = data.get("type"), data.get("tmdbId")
    if kind not in ("movie", "tv") or type(tmdb_id) is not int or not 0 < tmdb_id < 10**10:
        raise Problem("Unknown title.")
    return kind, tmdb_id


# ---------- pages and posters ----------
@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/img/<size>/<name>")
def image(size, name):
    """Posters come through our server, so visitors on blocking networks still see them."""
    if size not in ("w92", "w185", "w342", "w500") or not re.fullmatch(r"[\w-]+\.(jpg|jpeg|png)", name):
        raise Problem("Not found.", 404)
    content, mime = sources.poster(size, name)
    return Response(content, mimetype=mime, headers={"Cache-Control": "public, max-age=86400"})


# ---------- films, books, lists ----------
@app.get("/api/config")
def config():
    user = current_user()
    return jsonify(ready=sources.has_key(), languages=titles.LANGUAGES,
                   googleClientId=os.getenv("GOOGLE_CLIENT_ID", ""),
                   user={"name": user["name"], "admin": is_admin(user)} if user else None,
                   emailReady=bool(os.getenv("SMTP_HOST")),
                   books=[b["book"] for b in books.CURATED])


@app.get("/api/providers")
def providers():
    return jsonify(titles.provider_list())


@app.get("/api/browse")
def browse():
    page = max(1, min(500, request.args.get("page", 1, type=int)))
    found = titles.discover(arg_kind("movie"), arg_lang(), request.args.get("sort", "popular"),
                            page, arg_providers())
    with_books(found["results"])
    return jsonify(found)


@app.get("/api/from-books")
def from_books():
    return jsonify(results=books.showcase())


@app.get("/api/search")
def search():
    query = text(request.args.get("q"), 200)
    if not query:
        raise Problem("Type something to search.")
    return jsonify(results=with_books(titles.search(query, arg_kind("all"), arg_lang(),
                                                    request.args.get("all") == "1", arg_providers())))


@app.get("/api/novel")
def novel():
    query = text(request.args.get("q"), 200)
    if not query:
        raise Problem("Type the name of a book.")
    suggested = db.rows("SELECT book, type, tmdb_id AS id FROM suggestions WHERE status = 'approved'")
    found = books.find(query, arg_kind("movie"), arg_lang(),
                       request.args.get("themes", "").split(",")[:5], arg_providers(),
                       request.args.get("exact") == "1", suggested)
    with_books(found["similar"])
    return jsonify(found)


@app.get("/api/lists")
def lists():
    return jsonify(books.LISTS)


@app.get("/api/lists/<list_id>")
def one_list(list_id):
    found = books.reading_list(list_id, arg_providers())
    if not found:
        raise Problem("List not found.", 404)
    return jsonify(found)


@app.get("/api/title/<any(movie, tv):kind>/<int:tmdb_id>")
def title(kind, tmdb_id):
    info = titles.details(kind, tmdb_id)
    with_books([info, *info["similar"]])
    user = current_user()
    uid = user["id"] if user else 0
    mine = db.rows("SELECT status FROM library WHERE user_id=? AND type=? AND tmdb_id=?", uid, kind, tmdb_id)
    found = db.reviews(uid, "r.type=? AND r.tmdb_id=? AND (r.hidden=0 OR r.user_id=?)", kind, tmdb_id, uid)
    return jsonify({**info, "reviews": found, "status": mine[0]["status"] if mine else None})


# ---------- reviews, library, suggestions ----------
@app.post("/api/reviews")
@signed_in
def save_review(user):
    data = body()
    kind, tmdb_id = title_ref(data)
    rating, review = data.get("rating"), text(data.get("body"), 2000)
    if type(rating) is not int or not 1 <= rating <= 5:
        raise Problem("Choose a rating from 1 to 5.")
    if len(review) < 3:
        raise Problem("Write a few words in your review.")
    info = titles.details(kind, tmdb_id)  # take title and poster from TMDB, not from the browser
    db.run("""INSERT INTO reviews (user_id,type,tmdb_id,title,poster,rating,body,spoiler) VALUES (?,?,?,?,?,?,?,?)
              ON CONFLICT (user_id,type,tmdb_id) DO UPDATE SET rating=excluded.rating, body=excluded.body,
              spoiler=excluded.spoiler, created=datetime('now')""",
           user["id"], kind, tmdb_id, info["title"], info["poster"], rating, review, int(data.get("spoiler") is True))
    return jsonify(ok=True)


@app.delete("/api/reviews/<int:review_id>")
@signed_in
def delete_review(user, review_id):
    # Hidden reviews stay, otherwise deleting and reposting would undo moderation.
    if not db.run("DELETE FROM reviews WHERE id=? AND user_id=? AND hidden=0", review_id, user["id"]):
        raise Problem("Review not found, or hidden by a moderator.", 404)
    return jsonify(ok=True)


@app.post("/api/reviews/<int:review_id>/report")
@signed_in
def report(user, review_id):
    if not db.rows("SELECT 1 FROM reviews WHERE id=? AND user_id<>? AND hidden=0", review_id, user["id"]):
        raise Problem("You cannot report this review.", 404)
    db.run("INSERT OR IGNORE INTO reports VALUES (?,?,?)",
           review_id, user["id"], text(body().get("reason"), 200) or "No reason given")
    return jsonify(ok=True)


@app.put("/api/library")
@signed_in
def library(user):
    data = body()
    kind, tmdb_id = title_ref(data)
    status = data.get("status")
    if status not in ("want", "watched"):
        db.run("DELETE FROM library WHERE user_id=? AND type=? AND tmdb_id=?", user["id"], kind, tmdb_id)
    else:
        info = titles.details(kind, tmdb_id)
        db.run("""INSERT INTO library (user_id,type,tmdb_id,title,language,poster,year,status) VALUES (?,?,?,?,?,?,?,?)
                  ON CONFLICT (user_id,type,tmdb_id) DO UPDATE SET status=excluded.status, updated=datetime('now')""",
               user["id"], kind, tmdb_id, info["title"], info["language"], info["poster"], info["year"], status)
    return jsonify(ok=True)


@app.post("/api/suggestions")
@signed_in
def suggest(user):
    data = body()
    kind, tmdb_id = title_ref(data)
    book = text(data.get("book"), 200)
    if len(book) < 2:
        raise Problem("Add the book name.")
    info = titles.details(kind, tmdb_id)
    added = db.run("""INSERT OR IGNORE INTO suggestions (user_id,book,type,tmdb_id,title,year,note)
                      VALUES (?,?,?,?,?,?,?)""",
                   user["id"], book, kind, tmdb_id, info["title"], info["year"], text(data.get("note"), 300))
    if not added:
        raise Problem("Someone has already suggested this one.", 409)
    return jsonify(ok=True)


@app.get("/api/dashboard")
@signed_in
def dashboard(user):
    uid = user["id"]
    data = dict(
        library=db.rows("""SELECT tmdb_id AS id, type, title, language, poster, year, status FROM library
                           WHERE user_id=? ORDER BY updated DESC, rowid DESC""", uid),
        mine=db.reviews(uid, "r.user_id=?", uid),
        latest=db.reviews(uid, "r.hidden=0", limit=15),
        suggestions=db.rows("SELECT book, title, status FROM suggestions WHERE user_id=? ORDER BY id DESC", uid),
        top=db.rows("""SELECT type, tmdb_id AS tmdbId, title, poster, ROUND(AVG(rating),1) AS average,
                       COUNT(*) AS count FROM reviews WHERE hidden=0 GROUP BY type, tmdb_id
                       ORDER BY average DESC, count DESC LIMIT 5"""))
    with_books(data["library"])
    return jsonify(data)


# ---------- moderation ----------
@app.get("/api/admin")
@admin_only
def queue():
    return jsonify(
        reports=db.rows("""SELECT r.id, u.name, r.title, r.body, COUNT(*) AS count,
                           GROUP_CONCAT(p.reason, ' | ') AS reasons FROM reports p
                           JOIN reviews r ON r.id=p.review_id JOIN users u ON u.id=r.user_id
                           WHERE r.hidden=0 GROUP BY r.id ORDER BY count DESC"""),
        suggestions=db.rows("""SELECT id, book, type, tmdb_id AS tmdbId, title, year, note FROM suggestions
                               WHERE status='pending' ORDER BY id"""))


@app.post("/api/admin/reviews/<int:review_id>")
@admin_only
def moderate_review(review_id):
    action = body().get("action")
    if action == "hide":
        db.run("UPDATE reviews SET hidden=1 WHERE id=?", review_id)
    elif action != "keep":
        raise Problem("Unknown action.")
    db.run("DELETE FROM reports WHERE review_id=?", review_id)
    return jsonify(ok=True)


@app.post("/api/admin/suggestions/<int:suggestion_id>")
@admin_only
def moderate_suggestion(suggestion_id):
    status = {"approve": "approved", "reject": "rejected"}.get(body().get("action"))
    if not status:
        raise Problem("Unknown action.")
    db.run("UPDATE suggestions SET status=? WHERE id=?", status, suggestion_id)
    return jsonify(ok=True)


if __name__ == "__main__":
    from waitress import serve

    port = int(os.getenv("PORT", "3000"))
    for name in ("TMDB_API_KEY", "SECRET_KEY"):
        if not os.getenv(name):
            print(f"Note: {name} is not set in .env")
    print(f"Chitrakatha running at http://localhost:{port}")
    serve(app, host=os.getenv("HOST", "127.0.0.1"), port=port)

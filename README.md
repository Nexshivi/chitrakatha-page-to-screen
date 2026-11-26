# Chitrakatha (Python)

Indian films and TV shows, book-to-screen search, reading lists, reviews and moderation.
Backend: Python (Flask + SQLite). Frontend: HTML, CSS and JavaScript in `static/`.

## Run it
You need Python 3.10 or newer. In this folder:

    python -m venv .venv
    .venv\Scripts\activate            # Windows
    source .venv/bin/activate         # macOS / Linux
    pip install -r requirements.txt
    copy .env.example .env            # macOS / Linux: cp .env.example .env
    python app.py

Fill in `.env` (TMDB key, email, SECRET_KEY), then open http://localhost:3000

Check the hand-added book list against TMDB (do this once):

    python check_books.py

Fix any MISSING line in `data/curated.json`.

## Accounts
Readers can register with email and password, or use Google (optional).

- **Forgot password:** fill in the SMTP settings in `.env` to send real emails (use your email
  provider's SMTP details). Without them, a local test server prints the reset link in the terminal.
  With HTTPS=1 nothing is printed.
- **Moderator account:** put your email in ADMIN_EMAILS. If you register with a password, use
  "Forgot password" once. That proves the address is yours, then log in to see "Moderate".
- **Upgrading from the previous version:** back up `instance/app.db`, copy over your `.env`, and add
  the new settings from `.env.example`. The database upgrades itself on first start.

## Turn on Google sign-in (optional)
1. Open https://console.cloud.google.com, create a project, and set up the OAuth consent screen.
2. Under Credentials, create an OAuth client ID of type "Web application".
3. Add Authorised JavaScript origins: `http://localhost` and `http://localhost:3000`
   (later, your https address).
4. Put the client ID in `.env` as GOOGLE_CLIENT_ID and your own Gmail in ADMIN_EMAILS.
5. Restart. Sign in with that Gmail and a "Moderate" link appears.

Without a client ID, email and password accounts still work.

## Moderation
Signed-in readers can report reviews and suggest adaptations. Nothing is hidden or published
automatically: you decide on the Moderate page. Check that a suggestion really is based on
the book before approving it.

## Add books and lists
- `data/curated.json`: book, author, aliases (include native script), themes, adaptations
  (title, year, optional `"type": "tv"`, optional `"also"` for other titles TMDB may use).
- `data/lists.json`: each list names books exactly as written in curated.json.

## Put it online
Use a host with Python and a persistent disk. Set the `.env` values as environment variables,
plus HOST=0.0.0.0, HTTPS=1, DB_FILE on the persistent disk, and TRUST_PROXY=1 if one reverse
proxy sits in front. Back up the database file.

## Before opening to the public
- Add a privacy policy: you store each user's name, email, password hash and (for Google users) Google ID.
- Add the official TMDB logo to the footer, less prominent than your own name.
- TMDB's free API is for non-commercial use only.
- Posters pass through your server, which uses your bandwidth.

## Look and feel
- Colours and the font are variables at the top of `static/styles.css`. The logo is `static/logo.svg`.
- Apple devices show SF Pro Rounded. Others use Nunito, bundled in `static/fonts` (licence included).
- A card shows a book title only for adaptations in `data/curated.json` or approved suggestions.
  An adaptation missing from both shows no book line until you add it.

## Limits
- Your server must be able to reach TMDB. Some Indian networks block it.
- The streaming filter covers subscription, free and ad-supported services in India. It applies
  to browsing, search (top 30 results), book matches and lists, not the "similar" row on a title page.
- Spelling correction works against the curated list; other books depend on Open Library.
- Native-script names are listed for most, not all, Indian-language books.
- Similar titles are rule-based.
- Data from the earlier Node version is not carried over.
- New email addresses are not confirmed at registration. Add that before a large public launch.

# Chitrakatha 🎬📖

Where movies, TV shows and books meet through storytelling. Chitrakatha helps you discover Indian films and shows, and find screen adaptations of books.

## Features
- Search and browse Indian movies and TV shows by language
- Find screen adaptations of books, with cast and similar titles
- Search book names in English or Indian scripts, with spelling correction for listed books
- Reading lists and a streaming service filter
- Watchlist, reviews and personal dashboard
- Email or Google login, with password reset
- Review reporting and moderation tools
- Light and dark mode, responsive on phones, tablets and desktops

## Built With
- **Frontend:** HTML, CSS, JavaScript (in `static/`)
- **Backend:** Python, Flask, SQLite
- **Data sources:** TMDB, Open Library, Wikidata

## How It Works
1. The browser loads `static/index.html` and `static/app.js`.
2. `app.js` asks the Python backend for data, such as a movie search.
3. The backend gets the data from TMDB or the database and sends it back.
4. `app.js` shows it on the page.

The backend keeps your TMDB API key hidden from visitors.

## Project Structure
```
├── app.py            # Web server and routes
├── auth.py           # Login, registration, password reset
├── books.py          # Book-to-screen matching
├── titles.py         # Movie and TV search
├── sources.py        # Calls to outside services
├── db.py             # Database
├── check_books.py    # Checks the book list against TMDB
├── data/
│   ├── curated.json  # Books and their adaptations
│   └── lists.json    # Reading lists
├── static/
│   ├── index.html    # Page skeleton
│   ├── app.js        # Page content and interactions
│   ├── theme.js      # Light and dark mode
│   ├── styles.css    # Design
│   ├── logo.svg      # Logo
│   └── fonts/        # Nunito font
├── requirements.txt  # Python packages
└── .env.example      # Settings template
```

## Getting Started
You need Python 3.10 or newer and a free [TMDB API key](https://www.themoviedb.org/settings/api).

1. Download or clone this repository and open a terminal in its folder.
2. Create a virtual environment:
   ```
   python -m venv .venv
   ```
3. Activate it:
   - Windows: `.venv\Scripts\activate`
   - macOS/Linux: `source .venv/bin/activate`
4. Install the packages:
   ```
   pip install -r requirements.txt
   ```
5. Copy `.env.example` to `.env`, then fill in `TMDB_API_KEY`, `CONTACT` (your email) and `SECRET_KEY` (a long random text). To make one:
   ```
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
6. (Optional) Check the book list against TMDB:
   ```
   python check_books.py
   ```
7. Start the website:
   ```
   python app.py
   ```
8. Open http://localhost:3000

Never upload your `.env` file to GitHub.

### Optional Settings
- **Google login:** set `GOOGLE_CLIENT_ID`, and add `http://localhost` and `http://localhost:3000` as authorised JavaScript origins in Google Cloud.
- **Password reset emails:** fill in the `SMTP_*` values. Without them, the reset link prints in the terminal during local testing.
- **Moderator access:** put your email in `ADMIN_EMAILS`. If you registered with a password, use "Forgot password" once to verify the email.

## Adding Books
Edit `data/curated.json`. Each book has a name, author, aliases (including names in Indian scripts), themes and its adaptations (title and year). Reading lists in `data/lists.json` must use the book names exactly as written there.

## Deployment
GitHub Pages cannot run Python. Use a host that runs Python and has a persistent disk. Set the `.env` values as environment variables, plus `HOST=0.0.0.0`, `HTTPS=1`, `APP_URL` (your website address) and `DB_FILE` (a path on the persistent disk).

## Limitations
- Some networks block TMDB, so movies may not load.
- A book label appears on a card only for listed or approved adaptations.
- The book list needs checking for accuracy.
- New email addresses are not confirmed at registration.
- Similar-title matching is rule-based and may sometimes feel loose.

## Credits
This product uses the TMDB API but is not endorsed or certified by TMDB.
Book data from Open Library and Wikidata. Streaming availability from JustWatch.
Nunito font under the SIL Open Font License.

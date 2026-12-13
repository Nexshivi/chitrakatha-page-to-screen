"""Run `python check_books.py` to see which curated titles TMDB can match."""
from dotenv import load_dotenv
load_dotenv()
import books  # noqa: E402  (must come after load_dotenv)

missing = 0
for book in books.CURATED:
    for item in [*book["adaptations"], *book.get("similar", [])]:
        match = books.resolve(item)
        if match:
            print(f"ok      {book['book']} -> {match['card']['title']} ({match['card']['year']})")
        else:
            missing += 1
            print(f"MISSING {book['book']} -> {item['title']} ({item['year']})")
print(f"\n{missing} title(s) need fixing in data/curated.json")

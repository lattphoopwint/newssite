# NewsSite

A minimalist news website with:
- Sign up / login / logout
- Admin-only news upload (.txt files)
- Authenticated users can view news articles
- Admin can create, edit, and delete articles

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Then open: <http://localhost:5000>

## Default users for testing

- **Admin user**
  - Username: `admin`
  - Password: `Admin@123`

- **Reader user**
  - Username: `reader`
  - Password: `Reader@123`

You can override these with environment variables before running:
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `READER_USERNAME`
- `READER_PASSWORD`

Uploaded article files are stored in the `articles/` folder.

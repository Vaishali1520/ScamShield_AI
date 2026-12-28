"""Run this once to create the SQLite database:  python init_db.py"""
from app import create_app
from database import init_db

if __name__ == "__main__":
    app = create_app()
    init_db(app)
    print("Database ready:", app.config["DATABASE"])

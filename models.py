"""Database models for the demo storefront's product catalog."""
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    price_cents = db.Column(db.Integer, nullable=False)


SEED_PRODUCTS = [
    {"name": "Trail Jacket", "price_cents": 8900},
    {"name": "Insulated Bottle", "price_cents": 2400},
    {"name": "Camp Backpack", "price_cents": 6500},
]

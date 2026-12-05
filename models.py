"""Database models for the demo storefront's product catalog."""
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    price_cents = db.Column(db.Integer, nullable=False)


class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)


SEED_PRODUCTS = [
    {"name": "Trail Jacket", "price_cents": 8900},
    {"name": "Insulated Bottle", "price_cents": 2400},
    {"name": "Camp Backpack", "price_cents": 6500},
]

SEED_CUSTOMERS = [
    {"name": "Asha Rao", "email": "asha@example.com"},
    {"name": "Ben Ortiz", "email": "ben@example.com"},
]

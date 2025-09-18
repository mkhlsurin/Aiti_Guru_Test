# app.py
from __future__ import annotations
from flask import Flask, request, jsonify
from sqlalchemy import create_engine, ForeignKey, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, Session
from sqlalchemy.dialects.sqlite import INTEGER
from decimal import Decimal

# Настройки (SQLite файл)

DB_URL = "sqlite:///app.db"

app = Flask(__name__)
engine = create_engine(DB_URL, echo=False, future=True)

# Модели

class Base(DeclarativeBase):
    pass

class Client(Base):
    __tablename__ = "client"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    address: Mapped[str | None]

class CustomerOrder(Base):
    __tablename__ = "customer_order"
    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("client.id"))
    status: Mapped[str] = mapped_column(default="new")
    client: Mapped[Client] = relationship()

class Product(Base):
    __tablename__ = "product"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    qty_on_hand: Mapped[int] = mapped_column(INTEGER, default=0)
    # храним как строку "12.34" для простоты
    price: Mapped[str] = mapped_column(default="0.00")  

class OrderItem(Base):
    __tablename__ = "order_item"
    order_id: Mapped[int] = mapped_column(ForeignKey("customer_order.id"), primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(INTEGER, default=0)
    # Зафиксируем цены в момент добавления
    unit_price: Mapped[str] = mapped_column(default="0.00")  
    order: Mapped[CustomerOrder] = relationship()
    product: Mapped[Product] = relationship()


# Инициализация БД + демо-данные

def init_db():
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        # если пусто — создадим демо
        if not s.execute(select(Client).limit(1)).first():
            c = Client(name="Alice", address="Moscow, Russia")
            s.add(c)
            s.flush()
            o = CustomerOrder(client_id=c.id, status="new")
            s.add(o)
            p1 = Product(name="Phone", qty_on_hand=10, price="500.00")
            p2 = Product(name="Laptop", qty_on_hand=5, price="10000.00")
            s.add_all([p1, p2])
            s.commit()

# Инициализируем Базу
init_db()

# Добавить товар в заказ
@app.post("/orders/<int:order_id>/items")
def add_item(order_id: int):
    """
    Структура JSON:
    {
      "product_id": 1,
      "quantity": 2
    }

    Логика:

    - заказ и товар должны существовать
    - если товара не хватает на складе => 409
    - если позиция уже есть => увеличиваем quantity
    - иначе создаём новую с unit_price = текущей цене товара
    - уменьшаем склад на добавленное количество

    """
    body = request.get_json(silent=True) or {}
    product_id = body.get("product_id")
    quantity = body.get("quantity")

    #Добавим простую валидацию
    if not isinstance(product_id, int) or not isinstance(quantity, int):
        return jsonify({"error": "product_id and quantity must be integers"}), 400
    if quantity <= 0:
        return jsonify({"error": "quantity must be > 0"}), 400

    with Session(engine) as s:
        order = s.get(CustomerOrder, order_id)
        if not order:
            return jsonify({"error": f"order {order_id} not found"}), 404

        product = s.get(Product, product_id)
        if not product:
            return jsonify({"error": f"product {product_id} not found"}), 404

        # Та самая ошибка "Товара нет в наличии"
        if product.qty_on_hand < quantity:
            return jsonify({"error": "insufficient stock"}), 409

        item = s.get(OrderItem, {"order_id": order_id, "product_id": product_id})

        # уменьшили продукта количество на складе
        product.qty_on_hand -= quantity

        if item:
            item.quantity += quantity
            created = False
        else:
            # фиксируем текущую цену как unit_price
            item = OrderItem(
                order_id=order_id,
                product_id=product_id,
                quantity=quantity,
                unit_price=product.price
            )
            s.add(item)
            created = True

        s.commit()
        # Итоговая Сумма
        line_total = (Decimal(item.unit_price) if item.unit_price else Decimal("0.00")) * item.quantity
        return jsonify({
            "order_id": item.order_id,
            "product_id": item.product_id,
            "quantity": item.quantity,
            "unit_price": str(item.unit_price),
            "line_total": str(line_total),
            "remaining_stock": product.qty_on_hand
        }), (201 if created else 200)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)

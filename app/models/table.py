# pyrefly: ignore [missing-import]
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, UniqueConstraint, cast
# pyrefly: ignore [missing-import]
from sqlalchemy.orm import relationship, foreign
from ..db import Base
from datetime import datetime

class Table(Base):
    __tablename__ = "tables"

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, index=True, nullable=True)
    table_number = Column(String, index=True)
    qr_code = Column(Text, nullable=True)
    capacity = Column(Integer, default=4)
    status = Column(String, default="Vacant")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    orders = relationship(
        "Order",
        primaryjoin="cast(Table.id, String) == foreign(Order.table_id)",
        back_populates="table",
        viewonly=True
    )

    __table_args__ = (
        UniqueConstraint('restaurant_id', 'table_number', name='uix_restaurant_table'),
    )

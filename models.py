from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20))  # 'FARMER', 'MCC', 'DISTRIBUTOR', 'RETAILER'
    name = db.Column(db.String(100))
    location = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    
    # For Farmers: link to MCC (Many farmers → One MCC)
    mcc_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)

# Many-to-Many relationship table between MCC and Distributor
mcc_distributor = db.Table('mcc_distributor',
    db.Column('mcc_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('distributor_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('created_at', db.DateTime, default=datetime.utcnow)
)

class MilkCollection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    farmer_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    mcc_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    liters = db.Column(db.Float, nullable=False)
    lactation_stage = db.Column(db.String(50))
    status = db.Column(db.String(20), default='Pending')  # Pending, Confirmed
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    farmer = db.relationship('User', foreign_keys=[farmer_id])
    mcc = db.relationship('User', foreign_keys=[mcc_id])

class Packet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    qr_id = db.Column(db.String(50), unique=True)
    collection_id = db.Column(db.Integer, db.ForeignKey('milk_collection.id'))
    
    # Track current stage in supply chain
    current_stage = db.Column(db.String(20), default='MCC')  # FARMER, MCC, DISTRIBUTOR, RETAILER
    current_holder_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    
    collection = db.relationship('MilkCollection', backref='packets')
    current_holder = db.relationship('User', foreign_keys=[current_holder_id])

class PacketLog(db.Model):
    __tablename__ = 'packet_log'
    id = db.Column(db.Integer, primary_key=True)
    packet_id = db.Column(db.Integer, db.ForeignKey('packet.id'), nullable=False)
    
    # Who updated this log
    updated_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    updated_by_role = db.Column(db.String(20))  # FARMER, MCC, DISTRIBUTOR, RETAILER
    
    # Location details
    location = db.Column(db.String(100))
    gps_coords = db.Column(db.String(100))
    status_note = db.Column(db.String(200))
    
    # Stage information
    stage = db.Column(db.String(20))  # FARMER, MCC, DISTRIBUTOR, RETAILER
    
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    packet = db.relationship('Packet', backref=db.backref('logs', lazy=True, order_by='PacketLog.timestamp'))
    updated_by = db.relationship('User', foreign_keys=[updated_by_id])

import urllib.parse, uuid
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, User, MilkCollection, Packet, PacketLog, mcc_distributor

app = Flask(__name__)
app.secret_key = "secret_key_123"

# DB Config
password = urllib.parse.quote_plus("sumith098@@")
app.config['SQLALCHEMY_DATABASE_URI'] = f'mysql+pymysql://root:{password}@localhost/milk_tracability'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

@app.route('/')
def index():
    return render_template('index.html')

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- AUTH ROUTES ---

@app.route('/register', methods=['GET', 'POST'])
def register():
    mccs = User.query.filter_by(role='MCC').all()
    distributors = User.query.filter_by(role='DISTRIBUTOR').all()
    
    if request.method == 'POST':
        username = request.form['username']
        
        if User.query.filter_by(username=username).first():
            flash("Username already exists!")
            return redirect(url_for('register'))
            
        role = request.form['role']
        
        # Link farmers to MCC
        mcc_id = request.form.get('mcc_id') if role == 'FARMER' else None
        
        new_user = User(
            username=username,
            password=generate_password_hash(request.form['password'], method='pbkdf2:sha256'),
            role=role,
            name=request.form['name'],
            location=request.form['location'],
            phone=request.form['phone'],
            mcc_id=mcc_id
        )
        db.session.add(new_user)
        db.session.flush()  # Get the new user ID
        
        # If registering MCC, link to selected distributors (Many-to-Many)
        if role == 'MCC':
            distributor_ids = request.form.getlist('distributor_ids')  # Multiple distributors
            for dist_id in distributor_ids:
                if dist_id:
                    db.session.execute(
                        mcc_distributor.insert().values(
                            mcc_id=new_user.id,
                            distributor_id=int(dist_id)
                        )
                    )
        
        db.session.commit()
        flash("Registration successful! Please login.")
        return redirect(url_for('login'))
        
    return render_template('register.html', mccs=mccs, distributors=distributors)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(username=request.form['username']).first()
        if user and check_password_hash(user.password, request.form['password']):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash("Invalid credentials!")
    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    if current_user.role == 'MCC':
        p = MilkCollection.query.filter_by(mcc_id=current_user.id, status='Pending').all()
        c = MilkCollection.query.filter_by(mcc_id=current_user.id, status='Confirmed').all()
        
        # Get packets ready to transfer to distributor
        packets_to_send = Packet.query.filter_by(current_stage='MCC', current_holder_id=current_user.id).all()
        
        # Get linked distributors for this MCC
        linked_distributors = db.session.query(User).join(
            mcc_distributor, User.id == mcc_distributor.c.distributor_id
        ).filter(mcc_distributor.c.mcc_id == current_user.id).all()
        
        return render_template('mcc_dash.html', pending=p, confirmed=c, 
                             packets_to_send=packets_to_send, 
                             distributors=linked_distributors)
    
    elif current_user.role == 'DISTRIBUTOR':
        # Get packets at distributor stage
        my_packets = Packet.query.filter_by(current_stage='DISTRIBUTOR', current_holder_id=current_user.id).all()
        
        # Get retailers for transfer
        retailers = User.query.filter_by(role='RETAILER').all()
        
        return render_template('distributor_dash.html', packets=my_packets, retailers=retailers)
    
    elif current_user.role == 'RETAILER':
        # Get packets at retailer stage
        my_packets = Packet.query.filter_by(current_stage='RETAILER', current_holder_id=current_user.id).all()
        return render_template('retailer_dash.html', packets=my_packets)
    
    else:  # FARMER
        h = MilkCollection.query.filter_by(farmer_id=current_user.id).all()
        return render_template('farmer_dash.html', history=h)

# --- MANAGE MCC-DISTRIBUTOR LINKS ---

@app.route('/manage_distributors', methods=['GET', 'POST'])
@login_required
def manage_distributors():
    if current_user.role != 'MCC':
        flash("Access denied!")
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        # Get selected distributor IDs
        distributor_ids = request.form.getlist('distributor_ids')
        
        # Clear existing links
        db.session.execute(
            mcc_distributor.delete().where(mcc_distributor.c.mcc_id == current_user.id)
        )
        
        # Add new links
        for dist_id in distributor_ids:
            if dist_id:
                db.session.execute(
                    mcc_distributor.insert().values(
                        mcc_id=current_user.id,
                        distributor_id=int(dist_id)
                    )
                )
        
        db.session.commit()
        flash("Distributor partnerships updated!")
        return redirect(url_for('dashboard'))
    
    # GET request - show form
    all_distributors = User.query.filter_by(role='DISTRIBUTOR').all()
    
    # Get currently linked distributors
    linked_dist_ids = [d.id for d in db.session.query(User).join(
        mcc_distributor, User.id == mcc_distributor.c.distributor_id
    ).filter(mcc_distributor.c.mcc_id == current_user.id).all()]
    
    return render_template('manage_distributors.html', 
                         distributors=all_distributors, 
                         linked_ids=linked_dist_ids)

# --- MILK COLLECTION LOGIC ---

@app.route('/submit_milk', methods=['POST'])
@login_required
def submit_milk():
    entry = MilkCollection(
        farmer_id=current_user.id,
        mcc_id=current_user.mcc_id,
        liters=request.form['liters'],
        lactation_stage=request.form['lactation']
    )
    db.session.add(entry)
    db.session.commit()
    flash("Milk entry sent to MCC for confirmation!")
    return redirect(url_for('dashboard'))

@app.route('/confirm_milk/<int:id>')
@login_required
def confirm_milk(id):
    entry = MilkCollection.query.get(id)
    if entry and entry.mcc_id == current_user.id:
        entry.status = 'Confirmed'
        
        # Auto-generate 3 QR packets
        for _ in range(3):
            packet = Packet(
                qr_id=str(uuid.uuid4())[:8].upper(),
                collection_id=entry.id,
                current_stage='MCC',
                current_holder_id=current_user.id
            )
            db.session.add(packet)
            db.session.flush()
            
            # Create FARMER stage log (origin)
            farmer_log = PacketLog(
                packet_id=packet.id,
                updated_by_id=entry.farmer_id,
                updated_by_role='FARMER',
                location=entry.farmer.location,
                status_note=f"Milk collected from {entry.farmer.name}'s farm",
                stage='FARMER',
                timestamp=entry.created_at
            )
            db.session.add(farmer_log)
            
            # Create MCC stage log (current)
            mcc_log = PacketLog(
                packet_id=packet.id,
                updated_by_id=current_user.id,
                updated_by_role='MCC',
                location=current_user.location,
                status_note=f"Received and packaged at {current_user.name}",
                stage='MCC'
            )
            db.session.add(mcc_log)
        
        db.session.commit()
        flash(f"Confirmed! {3} packets generated with QR codes.")
    return redirect(url_for('dashboard'))

# --- PACKET TRANSFER ROUTES ---

@app.route('/transfer_to_distributor/<int:packet_id>', methods=['POST'])
@login_required
def transfer_to_distributor(packet_id):
    if current_user.role != 'MCC':
        flash("Unauthorized action!")
        return redirect(url_for('dashboard'))
    
    packet = Packet.query.get_or_404(packet_id)
    
    if packet.current_stage != 'MCC' or packet.current_holder_id != current_user.id:
        flash("Cannot transfer this packet!")
        return redirect(url_for('dashboard'))
    
    # Get selected distributor from form
    distributor_id = request.form.get('distributor_id')
    distributor = User.query.get(distributor_id)
    
    if not distributor or distributor.role != 'DISTRIBUTOR':
        flash("Invalid distributor selected!")
        return redirect(url_for('dashboard'))
    
    # Verify this distributor is linked to this MCC
    is_linked = db.session.query(mcc_distributor).filter(
        mcc_distributor.c.mcc_id == current_user.id,
        mcc_distributor.c.distributor_id == distributor_id
    ).first()
    
    if not is_linked:
        flash("This distributor is not linked to your MCC!")
        return redirect(url_for('dashboard'))
    
    # Update packet stage
    packet.current_stage = 'DISTRIBUTOR'
    packet.current_holder_id = distributor.id
    
    # Get GPS if available
    gps = request.form.get('gps', '')
    
    # Create log entry
    log = PacketLog(
        packet_id=packet.id,
        updated_by_id=current_user.id,
        updated_by_role='MCC',
        location=request.form.get('location', current_user.location),
        gps_coords=gps,
        status_note=f"Dispatched to distributor {distributor.name}",
        stage='DISTRIBUTOR'
    )
    
    db.session.add(log)
    db.session.commit()
    
    flash(f"Packet {packet.qr_id} transferred to {distributor.name}!")
    return redirect(url_for('dashboard'))

@app.route('/transfer_to_retailer/<int:packet_id>', methods=['POST'])
@login_required
def transfer_to_retailer(packet_id):
    if current_user.role != 'DISTRIBUTOR':
        flash("Unauthorized action!")
        return redirect(url_for('dashboard'))
    
    packet = Packet.query.get_or_404(packet_id)
    
    if packet.current_stage != 'DISTRIBUTOR' or packet.current_holder_id != current_user.id:
        flash("Cannot transfer this packet!")
        return redirect(url_for('dashboard'))
    
    retailer_id = request.form.get('retailer_id')
    retailer = User.query.get(retailer_id)
    
    if not retailer or retailer.role != 'RETAILER':
        flash("Invalid retailer!")
        return redirect(url_for('dashboard'))
    
    # Update packet stage
    packet.current_stage = 'RETAILER'
    packet.current_holder_id = retailer.id
    
    # Get GPS if available
    gps = request.form.get('gps', '')
    
    # Create log entry
    log = PacketLog(
        packet_id=packet.id,
        updated_by_id=current_user.id,
        updated_by_role='DISTRIBUTOR',
        location=request.form.get('location', current_user.location),
        gps_coords=gps,
        status_note=f"Delivered to retailer {retailer.name}",
        stage='RETAILER'
    )
    
    db.session.add(log)
    db.session.commit()
    
    flash(f"Packet {packet.qr_id} transferred to retailer!")
    return redirect(url_for('dashboard'))

@app.route('/mark_sold/<int:packet_id>', methods=['POST'])
@login_required
def mark_sold(packet_id):
    if current_user.role != 'RETAILER':
        flash("Unauthorized action!")
        return redirect(url_for('dashboard'))
    
    packet = Packet.query.get_or_404(packet_id)
    
    if packet.current_stage != 'RETAILER' or packet.current_holder_id != current_user.id:
        flash("Cannot mark this packet as sold!")
        return redirect(url_for('dashboard'))
    
    # Update packet stage to SOLD/DELIVERED
    packet.current_stage = 'SOLD'
    
    # Get GPS if available
    gps = request.form.get('gps', '')
    
    # Create final log entry
    log = PacketLog(
        packet_id=packet.id,
        updated_by_id=current_user.id,
        updated_by_role='RETAILER',
        location=current_user.location,
        gps_coords=gps,
        status_note=f"Sold to customer at {current_user.name}",
        stage='SOLD'
    )
    
    db.session.add(log)
    db.session.commit()
    
    flash(f"Packet {packet.qr_id} marked as sold!")
    return redirect(url_for('dashboard'))

# --- API FOR MOBILE TRACKING UPDATES ---

@app.route('/api/update_log', methods=['POST'])
def update_log():
    data = request.json
    packet = Packet.query.filter_by(qr_id=data.get('qr_id')).first()
    
    if not packet:
        return jsonify({"status": "error", "message": "Packet not found"}), 404
    
    # Create a tracking log entry
    new_log = PacketLog(
        packet_id=packet.id,
        updated_by_id=data.get('user_id'),
        updated_by_role=data.get('role', packet.current_stage),
        location=data.get('location', ''),
        gps_coords=data.get('gps', ''),
        status_note=data.get('note', 'Location updated'),
        stage=packet.current_stage
    )
    
    db.session.add(new_log)
    db.session.commit()
    
    return jsonify({"status": "success", "message": "Tracking updated"})

# --- CONSUMER TRACE ROUTE ---

@app.route('/trace/<qr_id>')
def trace(qr_id):
    packet = Packet.query.filter_by(qr_id=qr_id).first_or_404()
    logs = PacketLog.query.filter_by(packet_id=packet.id).order_by(PacketLog.timestamp.asc()).all()
    return render_template('consumer.html', packet=packet, logs=logs)

@app.route('/logout')
def logout():
    logout_user()
    return redirect(url_for('login'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)

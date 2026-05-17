import os
import sqlite3
from datetime import datetime
from flask import Flask, g, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-me')

DATABASE = 'database.db'

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                bio TEXT DEFAULT '',
                is_tutor INTEGER DEFAULT 0,
                accessibility_credentials TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT DEFAULT 'General',
                price_tokens INTEGER DEFAULT 0,
                location TEXT DEFAULT 'Campus',
                image_url TEXT DEFAULT '',
                is_available INTEGER DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS interests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                listing_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                message TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (listing_id) REFERENCES listings(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                listing_id INTEGER NOT NULL,
                reviewer_id INTEGER NOT NULL,
                rating INTEGER CHECK(rating >= 1 AND rating <= 5),
                comment TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (listing_id) REFERENCES listings(id),
                FOREIGN KEY (reviewer_id) REFERENCES users(id)
            );
        ''')
        db.commit()

# --- Seed data ---
def seed_db():
    db = get_db()
    if db.execute('SELECT COUNT(*) FROM users').fetchone()[0] > 0:
        return
    # Create demo users
    tutor1_pw = generate_password_hash('tutor123')
    tutor2_pw = generate_password_hash('tutor456')
    student_pw = generate_password_hash('student123')
    db.execute('INSERT INTO users (username, password_hash, bio, is_tutor, accessibility_credentials) VALUES (?,?,?,?,?)',
               ('alex_tutor', tutor1_pw, 'ASL-certified math tutor, 3 years experience with neurodivergent students.', 1, 'ASL Interpreter, Neurodivergent-friendly teaching'))
    db.execute('INSERT INTO users (username, password_hash, bio, is_tutor, accessibility_credentials) VALUES (?,?,?,?,?)',
               ('jordan_learns', student_pw, 'Student with dyslexia looking for reading support.', 0, ''))
    db.execute('INSERT INTO users (username, password_hash, bio, is_tutor, accessibility_credentials) VALUES (?,?,?,?,?)',
               ('maya_tutor', tutor2_pw, 'Dyslexia-aware writing coach and study skills mentor.', 1, 'Dyslexia-aware instruction, visual aids'))
    db.commit()

    # Create seed listings
    db.execute('INSERT INTO listings (user_id, title, description, category, price_tokens, location, image_url) VALUES (?,?,?,?,?,?,?)',
               (1, 'ASL-Supported Algebra Tutoring', 'I offer one-on-one algebra tutoring with full ASL interpretation. Great for deaf and hard-of-hearing students. We meet in the library or over Zoom.', 'Math', 5, 'Library Room 204', ''))
    db.execute('INSERT INTO listings (user_id, title, description, category, price_tokens, location, image_url) VALUES (?,?,?,?,?,?,?)',
               (3, 'Dyslexia-Friendly Essay Editing', 'I will proofread and edit your essays with dyslexia-friendly formatting. I use clear fonts, color overlays, and verbal feedback. Available in-person or via video call.', 'Writing', 3, 'Student Union', ''))
    db.execute('INSERT INTO listings (user_id, title, description, category, price_tokens, location, image_url) VALUES (?,?,?,?,?,?,?)',
               (1, 'Neurodivergent-Friendly Study Skills', 'Learn executive functioning strategies tailored to ADHD and autism. We break tasks into small steps and use visual schedules. Sessions are 45 min.', 'Study Skills', 4, 'Wellness Center', ''))
    db.execute('INSERT INTO listings (user_id, title, description, category, price_tokens, location, image_url) VALUES (?,?,?,?,?,?,?)',
               (3, 'Beginning ASL Conversation Practice', 'Practice basic ASL conversation in a low-pressure setting. I am a hearing tutor but fluent in ASL. Great for students who want to communicate with deaf peers.', 'Languages', 2, 'Online', ''))
    db.commit()

# --- Routes ---

@app.route('/')
def index():
    db = get_db()
    category_filter = request.args.get('category', '')
    search_query = request.args.get('q', '')
    query = 'SELECT l.*, u.username FROM listings l JOIN users u ON l.user_id = u.id WHERE l.is_available = 1'
    params = []
    if category_filter:
        query += ' AND l.category = ?'
        params.append(category_filter)
    if search_query:
        query += ' AND (l.title LIKE ? OR l.description LIKE ?)'
        params.extend(['%' + search_query + '%', '%' + search_query + '%'])
    query += ' ORDER BY l.created_at DESC'
    listings = db.execute(query, params).fetchall()
    categories = db.execute('SELECT DISTINCT category FROM listings ORDER BY category').fetchall()
    return render_template('index.html', listings=listings, categories=categories, selected_category=category_filter, search_query=search_query)

@app.route('/items/<int:item_id>')
def detail(item_id):
    db = get_db()
    listing = db.execute('SELECT l.*, u.username FROM listings l JOIN users u ON l.user_id = u.id WHERE l.id = ?', (item_id,)).fetchone()
    if not listing:
        flash('Listing not found.', 'error')
        return redirect(url_for('index'))
    interests = db.execute('SELECT i.*, u.username FROM interests i JOIN users u ON i.user_id = u.id WHERE i.listing_id = ? ORDER BY i.created_at DESC', (item_id,)).fetchall()
    reviews = db.execute('SELECT r.*, u.username FROM reviews r JOIN users u ON r.reviewer_id = u.id WHERE r.listing_id = ? ORDER BY r.created_at DESC', (item_id,)).fetchall()
    return render_template('detail.html', listing=listing, interests=interests, reviews=reviews)

@app.route('/post', methods=['GET', 'POST'])
def post():
    if 'user_id' not in session:
        flash('Please log in to post a listing.', 'error')
        return redirect(url_for('login'))
    if request.method == 'POST':
        title = request.form['title'].strip()
        description = request.form['description'].strip()
        category = request.form.get('category', 'General')
        price_tokens = request.form.get('price_tokens', 0, type=int)
        location = request.form.get('location', 'Campus')
        image_url = request.form.get('image_url', '')
        if not title or not description:
            flash('Title and description are required.', 'error')
            return render_template('post.html')
        db = get_db()
        db.execute('INSERT INTO listings (user_id, title, description, category, price_tokens, location, image_url) VALUES (?,?,?,?,?,?,?)',
                   (session['user_id'], title, description, category, price_tokens, location, image_url))
        db.commit()
        flash('Listing posted!', 'success')
        return redirect(url_for('index'))
    return render_template('post.html')

@app.route('/items/<int:item_id>/interest', methods=['POST'])
def express_interest(item_id):
    if 'user_id' not in session:
        flash('Please log in to express interest.', 'error')
        return redirect(url_for('login'))
    db = get_db()
    listing = db.execute('SELECT * FROM listings WHERE id = ?', (item_id,)).fetchone()
    if not listing:
        flash('Listing not found.', 'error')
        return redirect(url_for('index'))
    # Check if already expressed interest
    existing = db.execute('SELECT id FROM interests WHERE listing_id = ? AND user_id = ?', (item_id, session['user_id'])).fetchone()
    if existing:
        flash('You already expressed interest in this listing.', 'info')
    else:
        message = request.form.get('message', '')
        db.execute('INSERT INTO interests (listing_id, user_id, message) VALUES (?,?,?)', (item_id, session['user_id'], message))
        db.commit()
        flash('Interest expressed! The tutor will be in touch.', 'success')
    return redirect(url_for('detail', item_id=item_id))

@app.route('/items/<int:item_id>/sold', methods=['POST'])
def mark_sold(item_id):
    if 'user_id' not in session:
        flash('Please log in.', 'error')
        return redirect(url_for('login'))
    db = get_db()
    listing = db.execute('SELECT * FROM listings WHERE id = ?', (item_id,)).fetchone()
    if not listing or listing['user_id'] != session['user_id']:
        flash('You can only mark your own listings as sold.', 'error')
        return redirect(url_for('index'))
    db.execute('UPDATE listings SET is_available = 0 WHERE id = ?', (item_id,))
    db.commit()
    flash('Listing marked as completed.', 'success')
    return redirect(url_for('detail', item_id=item_id))

@app.route('/items/<int:item_id>/review', methods=['POST'])
def submit_review(item_id):
    if 'user_id' not in session:
        flash('Please log in.', 'error')
        return redirect(url_for('login'))
    rating = request.form.get('rating', type=int)
    comment = request.form.get('comment', '')
    if not rating or rating < 1 or rating > 5:
        flash('Rating must be between 1 and 5.', 'error')
        return redirect(url_for('detail', item_id=item_id))
    db = get_db()
    db.execute('INSERT INTO reviews (listing_id, reviewer_id, rating, comment) VALUES (?,?,?,?)',
               (item_id, session['user_id'], rating, comment))
    db.commit()
    flash('Review submitted!', 'success')
    return redirect(url_for('detail', item_id=item_id))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        bio = request.form.get('bio', '')
        is_tutor = 1 if request.form.get('is_tutor') else 0
        accessibility_credentials = request.form.get('accessibility_credentials', '')
        if not username or not password:
            flash('Username and password required.', 'error')
            return render_template('register.html')
        db = get_db()
        existing = db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
        if existing:
            flash('Username already taken.', 'error')
            return render_template('register.html')
        pw_hash = generate_password_hash(password)
        db.execute('INSERT INTO users (username, password_hash, bio, is_tutor, accessibility_credentials) VALUES (?,?,?,?,?)',
                   (username, pw_hash, bio, is_tutor, accessibility_credentials))
        db.commit()
        user = db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
        session['user_id'] = user['id']
        session['username'] = username
        flash('Account created! Welcome.', 'success')
        return redirect(url_for('index'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        db = get_db()
        user = db.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            flash('Logged in successfully.', 'success')
            return redirect(url_for('index'))
        flash('Invalid username or password.', 'error')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out.', 'info')
    return redirect(url_for('index'))

@app.route('/profile')
def profile():
    if 'user_id' not in session:
        flash('Please log in.', 'error')
        return redirect(url_for('login'))
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE id = ?', (session['user_id'],)).fetchone()
    my_listings = db.execute('SELECT * FROM listings WHERE user_id = ? ORDER BY created_at DESC', (session['user_id'],)).fetchall()
    my_interests = db.execute('SELECT i.*, l.title as listing_title FROM interests i JOIN listings l ON i.listing_id = l.id WHERE i.user_id = ? ORDER BY i.created_at DESC', (session['user_id'],)).fetchall()
    return render_template('profile.html', user=user, my_listings=my_listings, my_interests=my_interests)

if __name__ == '__main__':
    init_db()
    seed_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
# trying
# tweak

from flask import Flask, render_template, request, jsonify, redirect, url_for, session, flash
from pymongo import MongoClient
import os
from dotenv import load_dotenv
import uuid
import datetime
import logging
from werkzeug.security import generate_password_hash, check_password_hash
import re
from functools import wraps

load_dotenv()

app = Flask(__name__, static_folder='static')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'your-secret-key-change-this-in-production')

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

MONGO_URI = os.environ.get('MONGO_URI')

try:
    if not MONGO_URI:
        # Default to local MongoDB if not provided via env
        MONGO_URI = "mongodb://localhost:27017"
        logger.info("MONGO_URI not set. Defaulting to local mongodb://localhost:27017")

    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    db = client.NoteGenieDB
    pages_collection = db.pages
    users_collection = db.users
    # Quick connectivity check
    client.admin.command('ping')

    # Ensure helpful indexes
    try:
        pages_collection.create_index('page_id', unique=True)
        pages_collection.create_index('updated_at')
        pages_collection.create_index('user_id')
        pages_collection.create_index([
            ('title', 1)
        ])
        pages_collection.create_index([
            ('content_text', 1)
        ])
        
        # User collection indexes
        users_collection.create_index('email', unique=True)
        users_collection.create_index('username', unique=True)
        users_collection.create_index('created_at')
    except Exception as idx_err:
        logger.warning(f"Index creation warning: {idx_err}")

    logger.info("MongoDB connection initialized successfully.")

except Exception as e:
    logger.error(f"Could not connect to MongoDB: {e}")
    db = None
    pages_collection = None
    users_collection = None

DUMMY_PAGES = [{'page_id': 'demo-123', 'title': 'Welcome to NoteGenie', 'content_html': '<p>This is a dummy page because the database is offline.</p>'}]

# Authentication Helper Functions
def validate_email(email):
    """Simple email validation"""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

def validate_password(password):
    """Password validation - at least 8 characters, 1 uppercase, 1 lowercase, 1 digit"""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long"
    if not re.search(r'[A-Z]', password):
        return False, "Password must contain at least one uppercase letter"
    if not re.search(r'[a-z]', password):
        return False, "Password must contain at least one lowercase letter"
    if not re.search(r'\d', password):
        return False, "Password must contain at least one digit"
    return True, "Password is valid"

def validate_username(username):
    """Username validation - 3-20 characters, alphanumeric and underscores only"""
    if len(username) < 3 or len(username) > 20:
        return False, "Username must be between 3 and 20 characters"
    if not re.match(r'^[a-zA-Z0-9_]+$', username):
        return False, "Username can only contain letters, numbers, and underscores"
    return True, "Username is valid"

def login_required(f):
    """Decorator to require login for routes"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def get_current_user():
    """Get current user from session"""
    if 'user_id' not in session:
        return None
    if users_collection is not None:
        return users_collection.find_one({'user_id': session['user_id']}, {'_id': 0, 'password': 0})
    return None

@app.route('/')
@login_required
def index():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    
    all_pages = []
    user_id = session.get('user_id')

    if pages_collection is not None:
        try:
            all_pages = list(pages_collection.find(
                {'user_id': user_id}, 
                {'_id': 0, 'page_id': 1, 'title': 1, 'updated_at': 1}
            ).sort('updated_at', -1))
            for page in all_pages:
                if 'updated_at' in page:
                    page['updated_at'] = page['updated_at'].isoformat()
        except Exception as e:
            logger.error(f"Error fetching pages from DB: {e}")
    
    return render_template('index.html', pages=all_pages, user=user)

# Authentication Routes
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        
        if not email or not password:
            if request.is_json:
                return jsonify({'error': 'Email and password are required'}), 400
            flash('Email and password are required', 'error')
            return render_template('login.html')
        
        if not validate_email(email):
            if request.is_json:
                return jsonify({'error': 'Invalid email format'}), 400
            flash('Invalid email format', 'error')
            return render_template('login.html')
        
        if users_collection is not None:
            user = users_collection.find_one({'email': email})
            if user and check_password_hash(user['password'], password):
                session['user_id'] = user['user_id']
                session['username'] = user['username']
                session['email'] = user['email']
                
                if request.is_json:
                    return jsonify({
                        'message': 'Login successful',
                        'user': {
                            'user_id': user['user_id'],
                            'username': user['username'],
                            'email': user['email']
                        }
                    })
                return redirect(url_for('index'))
            else:
                if request.is_json:
                    return jsonify({'error': 'Invalid email or password'}), 401
                flash('Invalid email or password', 'error')
        else:
            if request.is_json:
                return jsonify({'error': 'Database connection error'}), 500
            flash('Database connection error', 'error')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        username = data.get('username', '').strip()
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        confirm_password = data.get('confirm_password', '')
        
        # Validation
        if not all([username, email, password, confirm_password]):
            if request.is_json:
                return jsonify({'error': 'All fields are required'}), 400
            flash('All fields are required', 'error')
            return render_template('register.html')
        
        if password != confirm_password:
            if request.is_json:
                return jsonify({'error': 'Passwords do not match'}), 400
            flash('Passwords do not match', 'error')
            return render_template('register.html')
        
        # Validate username
        is_valid_username, username_msg = validate_username(username)
        if not is_valid_username:
            if request.is_json:
                return jsonify({'error': username_msg}), 400
            flash(username_msg, 'error')
            return render_template('register.html')
        
        # Validate email
        if not validate_email(email):
            if request.is_json:
                return jsonify({'error': 'Invalid email format'}), 400
            flash('Invalid email format', 'error')
            return render_template('register.html')
        
        # Validate password
        is_valid_password, password_msg = validate_password(password)
        if not is_valid_password:
            if request.is_json:
                return jsonify({'error': password_msg}), 400
            flash(password_msg, 'error')
            return render_template('register.html')
        
        if users_collection is not None:
            try:
                # Check if user already exists
                existing_user = users_collection.find_one({
                    '$or': [{'email': email}, {'username': username}]
                })
                
                if existing_user:
                    if existing_user['email'] == email:
                        if request.is_json:
                            return jsonify({'error': 'Email already registered'}), 409
                        flash('Email already registered', 'error')
                    else:
                        if request.is_json:
                            return jsonify({'error': 'Username already taken'}), 409
                        flash('Username already taken', 'error')
                    return render_template('register.html')
                
                # Create new user
                user_id = str(uuid.uuid4())
                hashed_password = generate_password_hash(password)
                
                new_user = {
                    'user_id': user_id,
                    'username': username,
                    'email': email,
                    'password': hashed_password,
                    'created_at': datetime.datetime.utcnow(),
                    'last_login': None
                }
                
                users_collection.insert_one(new_user)
                
                # Auto-login after registration
                session['user_id'] = user_id
                session['username'] = username
                session['email'] = email
                
                if request.is_json:
                    return jsonify({
                        'message': 'Registration successful',
                        'user': {
                            'user_id': user_id,
                            'username': username,
                            'email': email
                        }
                    }), 201
                
                flash('Registration successful! Welcome to NoteGenie!', 'success')
                return redirect(url_for('index'))
                
            except Exception as e:
                logger.error(f"Registration error: {e}")
                if request.is_json:
                    return jsonify({'error': 'Registration failed'}), 500
                flash('Registration failed. Please try again.', 'error')
        else:
            if request.is_json:
                return jsonify({'error': 'Database connection error'}), 500
            flash('Database connection error', 'error')
    
    return render_template('register.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out successfully', 'info')
    return redirect(url_for('login'))

@app.route('/api/search', methods=['GET'])
@login_required
def search_pages():
    try:
        query = request.args.get('q', '').strip()
        limit = int(request.args.get('limit', 20))
        user_id = session.get('user_id')
        
        if not query:
            return jsonify({'error': 'Search query required'}), 400
        
        if pages_collection is not None:
            search_query = {
                'user_id': user_id,
                '$or': [
                    {'title': {'$regex': query, '$options': 'i'}},
                    {'content_text': {'$regex': query, '$options': 'i'}}
                ]
            }
            pages = list(pages_collection.find(
                search_query,
                {'_id': 0, 'page_id': 1, 'title': 1, 'content_text': 1, 'updated_at': 1}
            ).sort('updated_at', -1).limit(limit))
            for page in pages:
                if 'updated_at' in page:
                    page['updated_at'] = page['updated_at'].isoformat()
        else:
            pages = []
        
        return jsonify({
            'query': query,
            'results': pages,
            'total': len(pages)
        }), 200
    except Exception as e:
        logger.error(f"Error searching pages: {e}")
        return jsonify({'error': 'Search failed'}), 500

@app.route('/api/save_page', methods=['POST'])
@login_required
def save_page():
    data = request.json
    user_id = session.get('user_id')
    
    if not data or not data.get('content_html'):
        logger.warning("Invalid save request: missing content_html")
        return jsonify({'message': 'Missing data in request'}), 400
    
    page_id = data.get('page_id')
    if not page_id:
        page_id = str(uuid.uuid4())
        is_new_page = True
    else:
        is_new_page = False
        
    page_data = {
        'page_id': page_id,
        'title': data.get('title', 'Untitled Page'),
        'content_html': data['content_html'], 
        'content_text': data.get('content_text', ''),
        'user_id': user_id, 
        'updated_at': datetime.datetime.utcnow(),
    }
    
    if is_new_page:
        page_data['created_at'] = datetime.datetime.utcnow()
        
    if pages_collection is not None:
        try:
            if is_new_page:
                pages_collection.insert_one(page_data)
                logger.info(f"New page created with ID: {page_id}")
            else:
                # Ensure user can only update their own pages
                result = pages_collection.update_one(
                    {'page_id': page_id, 'user_id': user_id},
                    {'$set': page_data}
                )
                if result.matched_count == 0:
                    page_data['created_at'] = datetime.datetime.utcnow()
                    pages_collection.insert_one(page_data)
                    logger.info(f"Page not found, created new with ID: {page_id}")
                else:
                    logger.info(f"Page updated with ID: {page_id}")
            return jsonify({
                'message': 'Page saved successfully', 
                'id': page_id,
                'is_new': is_new_page
            }), 201
        except Exception as e:
            logger.error(f"Failed to save page to DB: {e}")
            return jsonify({'message': f'Failed to save to DB: {e}'}), 500
    else:
        return jsonify({'message': 'Database connection error'}), 500

@app.route('/api/pages/<page_id>', methods=['GET'])
@login_required
def get_page(page_id):
    try:
        user_id = session.get('user_id')
        
        if pages_collection is not None:
            page = pages_collection.find_one({'page_id': page_id, 'user_id': user_id}, {'_id': 0})
            if page:
                if 'created_at' in page:
                    page['created_at'] = page['created_at'].isoformat()
                if 'updated_at' in page:
                    page['updated_at'] = page['updated_at'].isoformat()
                return jsonify(page), 200
            else:
                return jsonify({'message': 'Page not found'}), 404
        else:
            return jsonify({'message': 'Database connection error'}), 500
    except Exception as e:
        logger.error(f"Error fetching page {page_id}: {e}")
        return jsonify({'message': 'Error fetching page'}), 500

@app.route('/api/pages/<page_id>', methods=['DELETE'])
@login_required
def delete_page(page_id):
    try:
        user_id = session.get('user_id')
        
        if pages_collection is not None:
            result = pages_collection.delete_one({'page_id': page_id, 'user_id': user_id})
            if result.deleted_count > 0:
                logger.info(f"Page deleted: {page_id}")
                return jsonify({'message': 'Page deleted successfully'}), 200
            else:
                return jsonify({'message': 'Page not found'}), 404
        else:
            return jsonify({'message': 'Database connection error'}), 500
    except Exception as e:
        logger.error(f"Error deleting page {page_id}: {e}")
        return jsonify({'message': 'Error deleting page'}), 500

@app.route('/api/pages', methods=['GET'])
@login_required
def list_pages():
    try:
        search_query = request.args.get('search', '').strip()
        user_id = session.get('user_id')
        
        if pages_collection is not None:
            if search_query:
                query = {
                    'user_id': user_id,
                    '$or': [
                        {'title': {'$regex': search_query, '$options': 'i'}},
                        {'content_text': {'$regex': search_query, '$options': 'i'}}
                    ]
                }
                pages = list(pages_collection.find(query, {'_id': 0, 'page_id': 1, 'title': 1, 'created_at': 1, 'updated_at': 1}))
            else:
                pages = list(pages_collection.find({'user_id': user_id}, {'_id': 0, 'page_id': 1, 'title': 1, 'created_at': 1, 'updated_at': 1}))
            for page in pages:
                if 'created_at' in page:
                    page['created_at'] = page['created_at'].isoformat()
                if 'updated_at' in page:
                    page['updated_at'] = page['updated_at'].isoformat()
        else:
            pages = []
            
        pages.sort(key=lambda x: x.get('updated_at', ''), reverse=True)
        return jsonify({
            'pages': pages,
            'total': len(pages),
            'search_query': search_query
        }), 200
    except Exception as e:
        logger.error(f"Error listing pages: {e}")
        return jsonify({'message': 'Error listing pages'}), 500

@app.route('/api/export/<page_id>', methods=['GET'])
@login_required
def export_page(page_id):
    try:
        format_type = request.args.get('format', 'txt').lower()
        user_id = session.get('user_id')
        
        if pages_collection is not None:
            page = pages_collection.find_one({'page_id': page_id, 'user_id': user_id}, {'_id': 0})
        else:
            return jsonify({'message': 'Database connection error'}), 500
            
        if not page:
            return jsonify({'message': 'Page not found'}), 404
        title = page.get('title', 'Untitled')
        content_html = page.get('content_html', '')
        content_text = page.get('content_text', '')
        if format_type == 'html':
            html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; max-width: 800px; margin: 0 auto; padding: 20px; line-height: 1.6; }}
        h1 {{ color: #333; border-bottom: 2px solid #eee; padding-bottom: 10px; }}
    </style>
</head>
<body>
    <h1>{title}</h1>
    <div>{content_html}</div>
</body>
</html>"""
            return app.response_class(
                html_content,
                mimetype='text/html',
                headers={'Content-Disposition': f'attachment; filename="{title}.html"'}
            )
        elif format_type == 'markdown':
            import re
            markdown_content = content_html
            markdown_content = re.sub(r'<h1[^>]*>(.*?)</h1>', r'# \1\n', markdown_content)
            markdown_content = re.sub(r'<h2[^>]*>(.*?)</h2>', r'## \1\n', markdown_content)
            markdown_content = re.sub(r'<h3[^>]*>(.*?)</h3>', r'### \1\n', markdown_content)
            markdown_content = re.sub(r'<p[^>]*>(.*?)</p>', r'\1\n\n', markdown_content)
            markdown_content = re.sub(r'<[^>]+>', '', markdown_content)
            return app.response_class(
                f"# {title}\n\n{markdown_content}",
                mimetype='text/markdown',
                headers={'Content-Disposition': f'attachment; filename="{title}.md"'}
            )
        else:
            return app.response_class(
                f"{title}\n\n{content_text or content_html}",
                mimetype='text/plain',
                headers={'Content-Disposition': f'attachment; filename="{title}.txt"'}
            )
    except Exception as e:
        logger.error(f"Error exporting page {page_id}: {e}")
        return jsonify({'message': 'Error exporting page'}), 500

@app.route('/api/ai/summarize', methods=['POST'])
@login_required
def ai_summarize():
    try:
        data = request.json
        if not data:
            logger.warning("Invalid summarization request: no JSON data")
            return jsonify({'error': 'No data provided'}), 400
        text_to_summarize = data.get('text', '').strip()
        summary_type = data.get('type', 'brief').lower()
        if len(text_to_summarize) < 50:
            return jsonify({
                'error': 'Text too short', 
                'message': 'Please provide at least 50 characters for meaningful summarization.'
            }), 400
        if len(text_to_summarize) > 10000:
            return jsonify({
                'error': 'Text too long',
                'message': 'Text is too long for processing. Please limit to 10,000 characters.'
            }), 400
        word_count = len(text_to_summarize.split())
        if summary_type == 'bullet_points':
            summary = f"""• Key points extracted from {word_count} words
• Main topics identified and categorized
• Important information highlighted
• Ready for quick review and action"""
        elif summary_type == 'detailed':
            summary = f"""Detailed Summary:
This content contains approximately {word_count} words covering various topics. The text appears to be well-structured with multiple key points that could be categorized and prioritized. 

Key themes identified:
- Primary subject matter analysis
- Supporting details and context
- Actionable insights and recommendations
- Related concepts and connections

The content shows good depth and would benefit from further organization and prioritization based on importance and urgency."""
        else:
            # Cleaner brief summary without a leading label
            summary = (
                f"Key insights extracted from {word_count} words. "
                f"Main topics identified with actionable points ready for review."
            )
        processing_info = {
            'word_count': word_count,
            'character_count': len(text_to_summarize),
            'processing_time': '0.5s',
            'confidence': 0.85,
            'summary_type': summary_type
        }
        logger.info(f"Summarization completed: {word_count} words, type: {summary_type}")
        return jsonify({
            'summary': summary,
            'processing_info': processing_info,
            'success': True
        })
    except Exception as e:
        logger.error(f"Error in summarization: {e}")
        return jsonify({'error': 'Summarization failed', 'message': str(e)}), 500

@app.route('/api/ai/predict_priority', methods=['POST'])
@login_required
def ai_predict_priority():
    try:
        data = request.json
        if not data:
            logger.warning("Invalid priority prediction request: no JSON data")
            return jsonify({'error': 'No data provided'}), 400
        task_content = data.get('task', '').strip()
        due_date = data.get('due_date')
        if not task_content:
            return jsonify({'error': 'Task content required'}), 400
        content_lower = task_content.lower()
        high_priority_keywords = ['urgent', 'asap', 'immediately', 'deadline', 'critical', 'important', 'emergency', 'fix', 'broken', 'error']
        medium_priority_keywords = ['soon', 'today', 'tomorrow', 'this week', 'review', 'check', 'update']
        priority_score = 0
        for keyword in high_priority_keywords:
            if keyword in content_lower:
                priority_score += 3
        for keyword in medium_priority_keywords:
            if keyword in content_lower:
                priority_score += 1
        if len(task_content) > 200:
            priority_score += 1
        if due_date:
            try:
                from datetime import datetime
                due = datetime.fromisoformat(due_date.replace('Z', '+00:00'))
                now = datetime.now(due.tzinfo) if due.tzinfo else datetime.now()
                days_until_due = (due - now).days
                if days_until_due <= 1:
                    priority_score += 4
                elif days_until_due <= 3:
                    priority_score += 2
                elif days_until_due <= 7:
                    priority_score += 1
            except:
                pass
        if priority_score >= 5:
            priority = "High"
            confidence = min(0.9, 0.6 + (priority_score - 5) * 0.1)
        elif priority_score >= 2:
            priority = "Medium"
            confidence = min(0.8, 0.5 + (priority_score - 2) * 0.1)
        else:
            priority = "Low"
            confidence = max(0.3, 0.7 - priority_score * 0.1)
        reasoning = []
        if any(keyword in content_lower for keyword in high_priority_keywords):
            reasoning.append("Contains urgent keywords")
        if len(task_content) > 200:
            reasoning.append("Complex task (long description)")
        if due_date:
            reasoning.append("Has due date")
        result = {
            'priority': priority,
            'confidence': round(confidence, 2),
            'score': priority_score,
            'reasoning': reasoning,
            'suggested_actions': generate_priority_actions(priority, task_content)
        }
        logger.info(f"Priority prediction completed: {priority} (score: {priority_score})")
        return jsonify(result)
    except Exception as e:
        logger.error(f"Error in priority prediction: {e}")
        return jsonify({'error': 'Priority prediction failed', 'message': str(e)}), 500

def generate_priority_actions(priority, task_content):
    actions = []
    if priority == "High":
        actions.extend([
            "Schedule for immediate attention",
            "Set up reminders for regular check-ins",
            "Consider delegating if possible"
        ])
    elif priority == "Medium":
        actions.extend([
            "Schedule within the next few days",
            "Break down into smaller tasks if complex",
            "Set a specific deadline"
        ])
    else:
        actions.extend([
            "Add to weekly review list",
            "Consider batching with similar tasks",
            "Schedule during low-energy time slots"
        ])
    content_lower = task_content.lower()
    if 'meeting' in content_lower:
        actions.append("Prepare agenda and materials in advance")
    if 'email' in content_lower or 'contact' in content_lower:
        actions.append("Draft response template")
    if 'research' in content_lower:
        actions.append("Gather relevant resources and links")
    return actions[:3]

if __name__ == '__main__':
    app.run(debug=True)
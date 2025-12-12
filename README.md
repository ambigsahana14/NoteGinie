# NoteGenie - AI-Powered Note Taking Application

A Flask-based note-taking application with AI features and voice assistant capabilities.

## Setup Instructions

1. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Environment Configuration**
   - Copy `.env.example` to `.env`
   - Update the values in `.env` with your actual configuration:
     - `MONGO_URI`: Your MongoDB connection string
     - `SECRET_KEY`: A secure random key for Flask sessions

3. **Run the Application**
   ```bash
   python app.py
   ```

## Features

- Rich text note editing
- Voice assistant integration
- AI-powered summarization
- MongoDB integration with fallback to in-memory storage
- Notion-inspired UI

## Development Notes

- The application will work without MongoDB (uses dummy data)
- Voice features require a modern browser with speech recognition support
- AI features are currently placeholder implementations

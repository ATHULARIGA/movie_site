#!/usr/bin/env python3
"""
Database setup script for the Movie Streaming Website
Run this script to initialize the database and create the admin user.
"""

from app import app, db, User
import os

def setup_database():
    """Initialize the database and create admin user if configured."""
    with app.app_context():
        # Create all database tables
        print("Creating database tables...")
        db.create_all()
        print("✓ Database tables created successfully")
        
        # Check for admin environment variables
        admin_username = os.getenv('ADMIN_USERNAME')
        admin_password = os.getenv('ADMIN_PASSWORD')
        admin_email = os.getenv('ADMIN_EMAIL')
        
        if not all([admin_username, admin_password, admin_email]):
            print("\n⚠️  Admin credentials not found in environment variables.")
            print("Set ADMIN_USERNAME, ADMIN_PASSWORD, and ADMIN_EMAIL to create an admin user.")
            return
        
        # Check if admin user already exists
        existing_admin = User.query.filter_by(username=admin_username).first()
        if existing_admin:
            print(f"✓ Admin user '{admin_username}' already exists")
            return
        
        # Create new admin user
        try:
            admin = User()
            admin.username = admin_username
            admin.email = admin_email
            admin.set_password(admin_password)
            admin.is_admin = True
            
            db.session.add(admin)
            db.session.commit()
            print(f"✓ Admin user '{admin_username}' created successfully")
            
        except Exception as e:
            print(f"✗ Error creating admin user: {e}")
            db.session.rollback()

if __name__ == '__main__':
    setup_database()
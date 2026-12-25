-- Sample seed data for MySQL 8.0 (matches app/seed.py)
USE exchange_db;

-- Demo users all use password: password123 (PBKDF2-SHA256 hashed)
INSERT IGNORE INTO users (id, username, email, display_name, password_hash) VALUES
    (1, 'alice', 'alice@example.com', 'Alice Patel', 'pbkdf2_sha256$100000$d385b68dffe62fd17117dcefe2bbb52e$3a51cc5e8d11658eda51b087b019f63409b39016fbd84e51c324fe92d7cf14e1'),
    (2, 'bob',   'bob@example.com',   'Bob Sharma',  'pbkdf2_sha256$100000$d385b68dffe62fd17117dcefe2bbb52e$3a51cc5e8d11658eda51b087b019f63409b39016fbd84e51c324fe92d7cf14e1'),
    (3, 'carol', 'carol@example.com', 'Carol Verma', 'pbkdf2_sha256$100000$d385b68dffe62fd17117dcefe2bbb52e$3a51cc5e8d11658eda51b087b019f63409b39016fbd84e51c324fe92d7cf14e1'),
    (4, 'david', 'david@example.com', 'David Nair',  'pbkdf2_sha256$100000$d385b68dffe62fd17117dcefe2bbb52e$3a51cc5e8d11658eda51b087b019f63409b39016fbd84e51c324fe92d7cf14e1'),
    (5, 'eve',   'eve@example.com',   'Eve Rao',     'pbkdf2_sha256$100000$d385b68dffe62fd17117dcefe2bbb52e$3a51cc5e8d11658eda51b087b019f63409b39016fbd84e51c324fe92d7cf14e1'),
    (6, 'frank', 'frank@example.com', 'Frank Iyer',  'pbkdf2_sha256$100000$d385b68dffe62fd17117dcefe2bbb52e$3a51cc5e8d11658eda51b087b019f63409b39016fbd84e51c324fe92d7cf14e1');

INSERT IGNORE INTO items (id, owner_id, title, description, category, `condition`, estimated_value, status) VALUES
    (1, 1, 'Acoustic Guitar',     'Yamaha F310 acoustic guitar with padded gig bag.',       'Music',       'LIKE_NEW', 220.00, 'AVAILABLE'),
    (2, 2, 'Mirrorless Camera',   'Compact 24MP mirrorless body with 16-50mm kit lens.',    'Photography', 'GOOD',     380.00, 'AVAILABLE'),
    (3, 3, 'City Road Bike',      'Lightweight aluminum commuter bicycle, 21-speed.',       'Sports',      'GOOD',     310.00, 'AVAILABLE'),
    (4, 4, 'Mechanical Keyboard', 'Hot-swappable 75% tactile mechanical keyboard.',         'Electronics', 'LIKE_NEW', 140.00, 'AVAILABLE'),
    (5, 5, '27" IPS Monitor',     'QHD 75Hz USB-C monitor suitable for coding and design.', 'Electronics', 'GOOD',     230.00, 'AVAILABLE'),
    (6, 6, 'Mini Camera Drone',   'Foldable 4K camera drone with spare batteries.',         'Photography', 'LIKE_NEW', 340.00, 'AVAILABLE');

INSERT IGNORE INTO trade_offers (id, user_id, offered_item_id, requested_item_id, note, status) VALUES
    (1, 1, 1, 2, 'Happy to include extra strings for the camera.', 'OPEN'),
    (2, 2, 2, 3, 'Looking for a reliable bike for weekend rides.', 'OPEN'),
    (3, 3, 3, 1, 'Starting guitar lessons, bike is tuned up!',     'OPEN'),
    (4, 6, 6, 2, 'Also interested in the Mirrorless Camera.',      'OPEN'),
    (5, 3, 3, 6, 'Backup option if the guitar trade falls through.','OPEN'),
    (6, 4, 4, 5, 'Upgrading my home office setup.',                'OPEN'),
    (7, 5, 5, 4, 'Switching to a laptop-only desk setup.',         'OPEN');

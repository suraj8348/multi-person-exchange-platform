-- MySQL 8.0 schema for CycleSwap (Multi-Person Exchange Platform)
-- Uses InnoDB for foreign keys, transactions, and row-level locking.

CREATE DATABASE IF NOT EXISTS exchange_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE exchange_db;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    email VARCHAR(120) NOT NULL UNIQUE,
    display_name VARCHAR(100) NOT NULL,
    password_hash VARCHAR(255) NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    owner_id INT NOT NULL,
    title VARCHAR(120) NOT NULL,
    description TEXT NOT NULL,
    category VARCHAR(60) NOT NULL DEFAULT 'General',
    `condition` VARCHAR(20) NOT NULL DEFAULT 'GOOD',
    estimated_value DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    status VARCHAR(20) NOT NULL DEFAULT 'AVAILABLE',
    version INT NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_items_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_items_value_non_negative CHECK (estimated_value >= 0),
    INDEX ix_items_status (status),
    INDEX ix_items_owner_status (owner_id, status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS trade_offers (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    offered_item_id INT NOT NULL,
    requested_item_id INT NOT NULL,
    note VARCHAR(255) NOT NULL DEFAULT '',
    status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
    version INT NOT NULL DEFAULT 1,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_offers_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_offers_offered_item FOREIGN KEY (offered_item_id) REFERENCES items (id) ON DELETE RESTRICT,
    CONSTRAINT fk_offers_requested_item FOREIGN KEY (requested_item_id) REFERENCES items (id) ON DELETE RESTRICT,
    CONSTRAINT ck_offer_distinct_items CHECK (offered_item_id <> requested_item_id),
    INDEX ix_offers_status (status),
    INDEX ix_offers_status_items (status, offered_item_id, requested_item_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS exchanges (
    id INT AUTO_INCREMENT PRIMARY KEY,
    cycle_length INT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    version INT NOT NULL DEFAULT 1,
    initiated_by_user_id INT NOT NULL,
    cancelled_by_user_id INT NULL,
    cancel_reason VARCHAR(255) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    completed_at DATETIME NULL,
    cancelled_at DATETIME NULL,
    expires_at DATETIME NULL,
    CONSTRAINT fk_exchanges_initiator FOREIGN KEY (initiated_by_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_exchanges_canceller FOREIGN KEY (cancelled_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
    CONSTRAINT ck_exchange_cycle_length CHECK (cycle_length >= 2 AND cycle_length <= 5),
    INDEX ix_exchanges_status (status),
    INDEX ix_exchanges_expires_at (expires_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS exchange_participants (
    id INT AUTO_INCREMENT PRIMARY KEY,
    exchange_id INT NOT NULL,
    offer_id INT NOT NULL,
    from_user_id INT NOT NULL,
    to_user_id INT NOT NULL,
    item_id INT NOT NULL,
    step_order INT NOT NULL,
    confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    confirmed_at DATETIME NULL,
    CONSTRAINT fk_part_exchange FOREIGN KEY (exchange_id) REFERENCES exchanges (id) ON DELETE CASCADE,
    CONSTRAINT fk_part_offer FOREIGN KEY (offer_id) REFERENCES trade_offers (id) ON DELETE RESTRICT,
    CONSTRAINT fk_part_from_user FOREIGN KEY (from_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_part_to_user FOREIGN KEY (to_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_part_item FOREIGN KEY (item_id) REFERENCES items (id) ON DELETE RESTRICT,
    CONSTRAINT uq_participant_exchange_item UNIQUE (exchange_id, item_id),
    CONSTRAINT uq_participant_exchange_user UNIQUE (exchange_id, from_user_id),
    CONSTRAINT uq_participant_exchange_offer UNIQUE (exchange_id, offer_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS exchange_events (
    id INT AUTO_INCREMENT PRIMARY KEY,
    exchange_id INT NULL,
    offer_id INT NULL,
    actor_user_id INT NULL,
    event_type VARCHAR(50) NOT NULL,
    detail VARCHAR(500) NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_events_exchange FOREIGN KEY (exchange_id) REFERENCES exchanges (id) ON DELETE CASCADE,
    CONSTRAINT fk_events_offer FOREIGN KEY (offer_id) REFERENCES trade_offers (id) ON DELETE SET NULL,
    CONSTRAINT fk_events_actor FOREIGN KEY (actor_user_id) REFERENCES users (id) ON DELETE SET NULL,
    INDEX ix_events_exchange_id (exchange_id),
    INDEX ix_events_type (event_type)
) ENGINE=InnoDB;

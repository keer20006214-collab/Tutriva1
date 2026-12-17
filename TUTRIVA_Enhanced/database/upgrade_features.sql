-- TUTRIVA additive upgrade. Safe to run repeatedly on MySQL 5.7+/8 and MariaDB.
USE tutriva;

-- Add cancellation_reason only if it does not exist.
SET @has_reason = (SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='bookings' AND COLUMN_NAME='cancellation_reason');
SET @sql = IF(@has_reason=0, 'ALTER TABLE bookings ADD COLUMN cancellation_reason VARCHAR(300) NULL AFTER cancelled_at', 'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

CREATE TABLE IF NOT EXISTS tutor_favorites (
  id INT AUTO_INCREMENT PRIMARY KEY, student_id INT NOT NULL, tutor_id INT NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_student_tutor_favorite (student_id,tutor_id),
  FOREIGN KEY (student_id) REFERENCES students(user_id) ON DELETE CASCADE,
  FOREIGN KEY (tutor_id) REFERENCES tutors(user_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS notifications (
  id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL, title VARCHAR(120) NOT NULL,
  message VARCHAR(500) NOT NULL, link VARCHAR(255) NULL, is_read TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_notifications_user_read (user_id,is_read,created_at)
) ENGINE=InnoDB;

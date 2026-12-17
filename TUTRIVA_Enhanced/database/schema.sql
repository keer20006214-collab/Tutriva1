-- ============================================================
-- TUTRIVA - Find. Connect. Learn.
-- MySQL schema (works on MySQL 5.7+, MySQL 8 and MariaDB 10.4+)
-- Run:  mysql -u root -p < database/schema.sql
-- ============================================================

CREATE DATABASE IF NOT EXISTS tutriva
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE tutriva;

-- Drop in dependency order so the script can be re-run safely.
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS notifications, tutor_favorites, activity_log, otp_codes, settings, reviews, featured_listings,
  featured_packages, commission_records, payments, group_participants, bookings,
  group_sessions, tutor_availability, tutor_locations, tutor_subjects, tutors,
  students, users;
SET FOREIGN_KEY_CHECKS = 1;

-- 1. USERS: common login/account details for students, tutors and admins
CREATE TABLE users (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  role          ENUM('student','tutor','admin') NOT NULL,
  full_name     VARCHAR(120) NOT NULL,
  email         VARCHAR(150) NOT NULL UNIQUE,
  mobile        VARCHAR(20)  NOT NULL UNIQUE,
  password_hash VARCHAR(255) NULL,            -- tutors/admin only (students use OTP)
  is_active     TINYINT(1) NOT NULL DEFAULT 1,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_login_at DATETIME NULL
) ENGINE=InnoDB;

-- 2. STUDENTS
CREATE TABLE students (
  user_id     INT PRIMARY KEY,
  grade_level VARCHAR(60)  NULL,
  school      VARCHAR(120) NULL,
  city        VARCHAR(80)  NULL,
  about       VARCHAR(500) NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 3. TUTORS (profile + qualification + current fees)
CREATE TABLE tutors (
  user_id                  INT PRIMARY KEY,
  photo                    VARCHAR(255) NULL,
  city                     VARCHAR(80)  NOT NULL,
  locality                 VARCHAR(120) NULL,
  highest_qualification    VARCHAR(120) NOT NULL,
  college                  VARCHAR(150) NOT NULL,
  specialization           VARCHAR(150) NULL,
  certifications           VARCHAR(500) NULL,
  total_experience_years   DECIMAL(4,1) NOT NULL DEFAULT 0,
  previous_experience      VARCHAR(800) NULL,
  intro                    VARCHAR(800) NULL,
  teaching_approach        VARCHAR(800) NULL,
  teaching_mode            ENUM('online','offline','both') NOT NULL DEFAULT 'both',
  individual_fee           DECIMAL(10,2) NOT NULL DEFAULT 0,
  group_enabled            TINYINT(1) NOT NULL DEFAULT 0,
  group_fee                DECIMAL(10,2) NOT NULL DEFAULT 0,
  max_group_capacity       INT NOT NULL DEFAULT 4,
  session_duration_minutes INT NOT NULL DEFAULT 60,
  is_verified              TINYINT(1) NOT NULL DEFAULT 0,   -- admin review badge
  is_suspended             TINYINT(1) NOT NULL DEFAULT 0,   -- admin can hide a tutor
  created_at               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- 4. TUTOR SUBJECTS
CREATE TABLE tutor_subjects (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  tutor_id         INT NOT NULL,
  subject_name     VARCHAR(80) NOT NULL,
  level            VARCHAR(80) NOT NULL,          -- class/grade/academic level
  experience_years DECIMAL(4,1) NOT NULL DEFAULT 0,
  description      VARCHAR(400) NULL,
  FOREIGN KEY (tutor_id) REFERENCES tutors(user_id) ON DELETE CASCADE,
  INDEX (subject_name)
) ENGINE=InnoDB;

-- 5. TUTOR LOCATIONS (PUBLIC teaching areas only - never a home address)
CREATE TABLE tutor_locations (
  id              INT AUTO_INCREMENT PRIMARY KEY,
  tutor_id        INT NOT NULL,
  city            VARCHAR(80)  NOT NULL,
  area            VARCHAR(120) NOT NULL,
  label           VARCHAR(150) NULL,              -- e.g. "Central Library, Indiranagar"
  latitude        DECIMAL(9,6) NOT NULL,
  longitude       DECIMAL(9,6) NOT NULL,
  travel_radius_km DECIMAL(5,1) NOT NULL DEFAULT 3,
  FOREIGN KEY (tutor_id) REFERENCES tutors(user_id) ON DELETE CASCADE,
  INDEX (city, area)
) ENGINE=InnoDB;

-- 6. TUTOR AVAILABILITY (weekly recurring slots; day_of_week 0=Monday ... 6=Sunday)
CREATE TABLE tutor_availability (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  tutor_id    INT NOT NULL,
  day_of_week TINYINT NOT NULL,
  start_time  TIME NOT NULL,
  end_time    TIME NOT NULL,
  FOREIGN KEY (tutor_id) REFERENCES tutors(user_id) ON DELETE CASCADE,
  INDEX (tutor_id, day_of_week)
) ENGINE=InnoDB;

-- 8. GROUP SESSIONS (one row per tutor/date/time/subject group)
CREATE TABLE group_sessions (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  tutor_id         INT NOT NULL,
  subject          VARCHAR(80) NOT NULL,
  mode             ENUM('online','offline') NOT NULL,
  session_date     DATE NOT NULL,
  start_time       TIME NOT NULL,
  end_time         TIME NOT NULL,
  capacity         INT NOT NULL,                  -- snapshot of tutor capacity
  fee_per_student  DECIMAL(10,2) NOT NULL,        -- snapshot of tutor group fee
  status           ENUM('open','completed','cancelled') NOT NULL DEFAULT 'open',
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (tutor_id) REFERENCES tutors(user_id) ON DELETE CASCADE,
  UNIQUE KEY uq_group_slot (tutor_id, session_date, start_time, subject, mode)
) ENGINE=InnoDB;

-- 7. BOOKINGS: permanent record of every request/session.
--    amount, duration, date and times are SNAPSHOTS: later fee changes never alter history.
CREATE TABLE bookings (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  student_id       INT NOT NULL,
  tutor_id         INT NOT NULL,
  subject          VARCHAR(80) NOT NULL,
  mode             ENUM('online','offline') NOT NULL,
  session_type     ENUM('individual','group') NOT NULL,
  group_session_id INT NULL,
  session_date     DATE NOT NULL,                 -- actual class date
  start_time       TIME NOT NULL,
  end_time         TIME NOT NULL,
  duration_minutes INT NOT NULL,
  amount           DECIMAL(10,2) NOT NULL,        -- fee at the time of booking
  location_note    VARCHAR(200) NULL,             -- chosen PUBLIC teaching area (offline)
  student_note     VARCHAR(400) NULL,
  status           ENUM('pending','accepted','rejected','confirmed','completed','cancelled')
                   NOT NULL DEFAULT 'pending',
  cancelled_by     ENUM('student','tutor','admin') NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,   -- when booking was made
  responded_at     DATETIME NULL,
  confirmed_at     DATETIME NULL,
  completed_at     DATETIME NULL,                 -- when marked completed
  cancelled_at     DATETIME NULL,
  cancellation_reason VARCHAR(300) NULL,
  FOREIGN KEY (student_id) REFERENCES students(user_id),
  FOREIGN KEY (tutor_id)   REFERENCES tutors(user_id),
  FOREIGN KEY (group_session_id) REFERENCES group_sessions(id),
  INDEX idx_slot (tutor_id, session_date, start_time),
  INDEX idx_student (student_id, status),
  INDEX idx_tutor (tutor_id, status)
) ENGINE=InnoDB;

-- 9. GROUP PARTICIPANTS
CREATE TABLE group_participants (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  group_session_id INT NOT NULL,
  booking_id       INT NOT NULL UNIQUE,
  student_id       INT NOT NULL,
  status           ENUM('requested','approved','rejected','cancelled','attended')
                   NOT NULL DEFAULT 'requested',
  joined_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (group_session_id) REFERENCES group_sessions(id) ON DELETE CASCADE,
  FOREIGN KEY (booking_id) REFERENCES bookings(id),
  FOREIGN KEY (student_id) REFERENCES students(user_id),
  UNIQUE KEY uq_one_seat_per_student (group_session_id, student_id)
) ENGINE=InnoDB;

-- 10. PAYMENTS (prototype: no real money moves). One payment row per booking.
CREATE TABLE payments (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  booking_id INT NOT NULL UNIQUE,                 -- UNIQUE => no duplicate payments
  student_id INT NOT NULL,
  tutor_id   INT NOT NULL,
  amount     DECIMAL(10,2) NOT NULL,
  method     ENUM('demo_upi','demo_online','cash') NOT NULL,
  status     ENUM('pending','paid','refunded') NOT NULL DEFAULT 'pending',
  reference  VARCHAR(60) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at    DATETIME NULL,
  FOREIGN KEY (booking_id) REFERENCES bookings(id),
  FOREIGN KEY (student_id) REFERENCES students(user_id),
  FOREIGN KEY (tutor_id)   REFERENCES tutors(user_id)
) ENGINE=InnoDB;

-- 11. COMMISSION RECORDS: exactly one per eligible (completed + paid) booking
CREATE TABLE commission_records (
  id                 INT AUTO_INCREMENT PRIMARY KEY,
  booking_id         INT NOT NULL UNIQUE,         -- UNIQUE => commission recorded once
  payment_id         INT NOT NULL UNIQUE,
  tutor_id           INT NOT NULL,
  gross_amount       DECIMAL(10,2) NOT NULL,
  commission_percent DECIMAL(5,2)  NOT NULL,      -- rate at that time
  commission_amount  DECIMAL(10,2) NOT NULL,
  net_amount         DECIMAL(10,2) NOT NULL,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (booking_id) REFERENCES bookings(id),
  FOREIGN KEY (payment_id) REFERENCES payments(id),
  FOREIGN KEY (tutor_id)   REFERENCES tutors(user_id)
) ENGINE=InnoDB;

-- 12. FEATURED LISTINGS (admin-configurable packages)
CREATE TABLE featured_packages (
  id        INT AUTO_INCREMENT PRIMARY KEY,
  days      INT NOT NULL,
  price     DECIMAL(10,2) NOT NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1
) ENGINE=InnoDB;

CREATE TABLE featured_listings (
  id             INT AUTO_INCREMENT PRIMARY KEY,
  tutor_id       INT NOT NULL,
  package_id     INT NULL,
  days           INT NOT NULL,
  amount         DECIMAL(10,2) NOT NULL,
  payment_method ENUM('demo_upi','demo_online','admin_grant') NOT NULL,
  reference      VARCHAR(60) NULL,
  status         ENUM('active','cancelled') NOT NULL DEFAULT 'active',
  start_at       DATETIME NOT NULL,
  end_at         DATETIME NOT NULL,               -- featured status expires automatically
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (tutor_id)   REFERENCES tutors(user_id) ON DELETE CASCADE,
  FOREIGN KEY (package_id) REFERENCES featured_packages(id) ON DELETE SET NULL,
  INDEX (tutor_id, end_at)
) ENGINE=InnoDB;

-- 13. REVIEWS (one per completed booking)
CREATE TABLE reviews (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  booking_id INT NOT NULL UNIQUE,
  student_id INT NOT NULL,
  tutor_id   INT NOT NULL,
  rating     TINYINT NOT NULL,
  comment    VARCHAR(500) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (booking_id) REFERENCES bookings(id),
  FOREIGN KEY (student_id) REFERENCES students(user_id),
  FOREIGN KEY (tutor_id)   REFERENCES tutors(user_id)
) ENGINE=InnoDB;

-- Supporting tables ------------------------------------------------------------
CREATE TABLE settings (
  name  VARCHAR(60) PRIMARY KEY,
  value VARCHAR(255) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE otp_codes (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  channel    ENUM('email','mobile') NOT NULL,
  identifier VARCHAR(150) NOT NULL,
  otp_hash   VARCHAR(255) NOT NULL,               -- OTP is stored hashed, never in plain text
  expires_at DATETIME NOT NULL,
  attempts   INT NOT NULL DEFAULT 0,
  used       TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX (identifier, used)
) ENGINE=InnoDB;

CREATE TABLE tutor_favorites (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  student_id INT NOT NULL,
  tutor_id   INT NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_student_tutor_favorite (student_id, tutor_id),
  FOREIGN KEY (student_id) REFERENCES students(user_id) ON DELETE CASCADE,
  FOREIGN KEY (tutor_id) REFERENCES tutors(user_id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE notifications (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  user_id    INT NOT NULL,
  title      VARCHAR(120) NOT NULL,
  message    VARCHAR(500) NOT NULL,
  link       VARCHAR(255) NULL,
  is_read    TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_notifications_user_read (user_id, is_read, created_at)
) ENGINE=InnoDB;

CREATE TABLE activity_log (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  user_id    INT NULL,
  action     VARCHAR(60) NOT NULL,
  details    VARCHAR(300) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  INDEX (created_at)
) ENGINE=InnoDB;

-- Default configuration -------------------------------------------------------
INSERT INTO settings (name, value) VALUES ('commission_percent', '10');
INSERT INTO featured_packages (days, price) VALUES (7, 99), (15, 179), (30, 299);

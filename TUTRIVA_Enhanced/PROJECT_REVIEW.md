# TUTRIVA – Code review and improvement notes

## Existing strengths
- Flask + MySQL separation with role-protected student, tutor and admin routes.
- Booking creation uses transactions and tutor-row locks to reduce slot/seat races.
- Booking fee/time snapshots preserve historical records when tutor profiles change.
- Unique constraints prevent duplicate payment rows, reviews per booking and commission rows.
- Passwords and OTPs are hashed; OTPs expire and have attempt limits.
- Tutor photo uploads check extensions and image signatures; public maps use teaching areas rather than home addresses.

## Weaknesses found and addressed in this update
1. **Destructive setup schema:** `database/schema.sql` drops and recreates tables. It remains a fresh-demo bootstrap only; existing installations must use `database/upgrade_features.sql`.
2. **Cancellation audit trail:** cancellation reason is now saved and returned with booking history. Student, tutor and admin cancellation paths pass the reason.
3. **No saved tutor workflow:** students can save/remove tutors from search cards and see saved tutors in their dashboard.
4. **No in-app event inbox:** student and tutor dashboards now show notifications for booking requests, accept/reject, payment, cancellation and class completion.
5. **Unsafe defaults:** the bundled database password was removed; the fallback Flask secret is generated at runtime; debug mode is off unless explicitly enabled; HTTPS secure-cookie mode can be enabled through environment configuration.
6. **OTP verification input:** OTP verification now rejects unknown channels before looking up a code.
7. **Packaging:** bundled virtual-environment files and Python bytecode caches are intentionally excluded from the deliverable.

## Important remaining limitations / next work
- Payments are simulated records only. Marking a demo payment as refunded does not move money. Integrate a real gateway and verified webhook flow before accepting real payments.
- Notifications are in-app only; email, SMS and browser push delivery are not implemented.
- Login throttling uses process memory and resets on restart; production deployment should use a shared persistent rate limiter.
- Booking rescheduling is not implemented. It needs a conflict-safe transaction that rechecks tutor availability, student overlap and group capacity.
- Database integration tests require MySQL. They were not run during this packaging step because a MySQL client/server and PyMySQL runtime were unavailable in the build environment.
- Set a stable, random `SECRET_KEY` in `.env`; the generated fallback changes after a process restart and invalidates existing sessions.
- Set `SESSION_COOKIE_SECURE=true` when serving the app over HTTPS. Keep `FLASK_DEBUG=false` outside local development.
- The current project is a prototype/college demonstration, not production-hardened for real payments or high traffic.

## Recommended next features (after the core demo)
1. Conflict-safe rescheduling with tutor/student approval.
2. Real email/SMS delivery and reminders before class.
3. Tutor document upload and admin verification review queue.
4. Persistent rate limiting, audit log filters and automated database backups.
5. Real payment gateway integration with webhook verification and refund reconciliation.

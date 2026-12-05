from sqlalchemy.engine import Connection

def install_booking_exclusivity(connection: Connection) -> None:
    """Install PostgreSQL booking triggers after the ORM tables exist."""

    # Shared trigger function that checks that the room booking’s BookingType matches the activity trying to link to it.
    # A PrivateSession requires private_session.
    # A GroupClass requires group_class.
    connection.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION require_activity_booking_type()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            UPDATE "RoomBooking"
            SET "BookingType" = "BookingType"
            WHERE "BookingID" = NEW."BookingID"
              AND "BookingType" = TG_ARGV[0];

            -- FOUND is false when the booking is missing or has the wrong
            -- type. SQLSTATE 23514 reports a check-constraint violation.
            IF NOT FOUND THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = 'Booking ' || NEW."BookingID"
                        || ' must exist and have type ' || TG_ARGV[0];
            END IF;

            RETURN NEW;
        END;
        $$;
    """)

    # Shared trigger function that checks that the activity trying to link to the BookingType matches.
    # A private_session requires PrivateSession.
    # A group_class requires GroupClass.
    connection.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION prevent_assigned_booking_type_change()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM "PrivateSession"
                WHERE "BookingID" = OLD."BookingID"
            ) OR EXISTS (
                SELECT 1
                FROM "GroupClass"
                WHERE "BookingID" = OLD."BookingID"
            ) THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = 'Cannot change the type of assigned booking '
                        || OLD."BookingID";
            END IF;

            -- An unassigned booking may change type. Returning NEW allows
            -- PostgreSQL to continue with the proposed update.
            RETURN NEW;
        END;
        $$;
    """)

    # Validate new private sessions and updates that assign a BookingID.
    connection.exec_driver_sql("""
        CREATE OR REPLACE TRIGGER private_session_booking_type
        BEFORE INSERT OR UPDATE OF "BookingID" ON "PrivateSession"
        FOR EACH ROW
        EXECUTE FUNCTION require_activity_booking_type('private_session');
    """)

    # Validate new group classes and updates that assign a BookingID.
    connection.exec_driver_sql("""
        CREATE OR REPLACE TRIGGER group_class_booking_type
        BEFORE INSERT OR UPDATE OF "BookingID" ON "GroupClass"
        FOR EACH ROW
        EXECUTE FUNCTION require_activity_booking_type('group_class');
    """)

    # Run the trigger only when the type value changes. The same-value
    # update used during activity assignment skips this guard.
    connection.exec_driver_sql("""
        CREATE OR REPLACE TRIGGER assigned_booking_type_change
        BEFORE UPDATE OF "BookingType" ON "RoomBooking"
        FOR EACH ROW
        WHEN (OLD."BookingType" IS DISTINCT FROM NEW."BookingType")
        EXECUTE FUNCTION prevent_assigned_booking_type_change();
    """)

def install_booking_status_consistency(connection: Connection) -> None:
    """Require linked activities and room bookings to agree at commit."""

    connection.exec_driver_sql("""
        CREATE OR REPLACE FUNCTION check_booking_status_consistency()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            -- Read the current rows because either status may have changed
            -- again since PostgreSQL queued this trigger.
            IF EXISTS (
                SELECT 1
                FROM "RoomBooking" AS booking
                JOIN "PrivateSession" AS activity
                    ON activity."BookingID" = booking."BookingID"
                WHERE booking."BookingID" = NEW."BookingID"
                  AND activity."Status" IS DISTINCT FROM booking."Status"
            ) OR EXISTS (
                SELECT 1
                FROM "RoomBooking" AS booking
                JOIN "GroupClass" AS activity
                    ON activity."BookingID" = booking."BookingID"
                WHERE booking."BookingID" = NEW."BookingID"
                  AND activity."Status" IS DISTINCT FROM booking."Status"
            ) THEN
                RAISE EXCEPTION USING
                    ERRCODE = '23514',
                    MESSAGE = 'Activity status must match room booking '
                        || NEW."BookingID" || ' status.';
            END IF;

            RETURN NULL;
        END;
        $$;
    """)

    # Check same status for all three tables 
    for table_name in ("PrivateSession", "GroupClass", "RoomBooking"):
        # Drop any existing trigger to avoid duplicates when re-running the script.
        connection.exec_driver_sql(f"""
            DROP TRIGGER IF EXISTS booking_status_consistency
            ON "{table_name}"
        """)

        # Create a trigger that checks the status consistency after each insert or update of the status or booking ID.
        connection.exec_driver_sql(f"""
            CREATE CONSTRAINT TRIGGER booking_status_consistency
            AFTER INSERT OR UPDATE OF "Status", "BookingID"
            ON "{table_name}"
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW
            EXECUTE FUNCTION check_booking_status_consistency()
        """)
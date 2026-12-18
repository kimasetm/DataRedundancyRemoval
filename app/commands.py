"""Command-line tools for the database and administrator accounts.

Run them from the project folder with the virtual environment active:

    flask --app run init-db                create missing tables (safe to repeat)
    flask --app run create-admin           create an administrator (asks for a password)
    flask --app run reset-admin-password   set a new password for an administrator
    flask --app run seed-demo              add fictional sample equipment
    flask --app run remove-demo            delete the sample equipment again

They use DATABASE_URL, so the same commands work on SQLite and on Neon.
Passwords are typed at a hidden prompt and never appear in the shell history.
"""

from datetime import date

import click

from .extensions import db
from .models import Equipment

# Fictional equipment for demonstrations. Every Asset ID starts with "DEMO-"
# so the sample rows are easy to recognise and remove. Manufacturer names and
# serial numbers are made up.
DEMO_PREFIX = "DEMO-"

DEMO_EQUIPMENT = [
    ("DEMO-LAP-0001", "Laptop", "Nimbus Computing", "AeroBook 14", "NMB-14A-77201", "Finance", "2026-01-12"),
    ("DEMO-LAP-0002", "Laptop", "Nimbus Computing", "AeroBook 16", "NMB-16B-77355", "Human Resources", "2026-02-03"),
    ("DEMO-DSK-0001", "Desktop Computer", "Vertex Systems", "Tower V7", "VTX-T7-30918", "Information Technology", "2025-11-20"),
    ("DEMO-MON-0001", "Monitor", "Clearview Displays", "CV-27 QHD", "CLV-27Q-55012", "Information Technology", "2025-11-20"),
    ("DEMO-PRN-0001", "Laser Printer", "Inkwell Imaging", "LaserPro 400", "IWI-LP4-90877", "Operations", "2025-09-08"),
    ("DEMO-NET-0001", "Network Switch", "Polaris Networks", "PN-S48 Managed", "PLN-S48-12045", "Information Technology", "2025-06-30"),
    ("DEMO-PHN-0001", "Desk Phone", "Echo Telecom", "EchoDesk 300", "ECT-300-44781", "Sales", "2026-03-15"),
    ("DEMO-TAB-0001", "Tablet", "Nimbus Computing", "SlateGo 11", "NMB-SG11-60322", "Marketing", "2026-04-02"),
    ("DEMO-PRJ-0001", "Projector", "Lumen Works", "LW-1080 Pro", "LMW-1080-23590", "Sales", "2025-12-01"),
    ("DEMO-SRV-0001", "Rack Server", "Vertex Systems", "RackLine R2", "VTX-R2-88104", "Information Technology", "2025-05-14"),
]

# One sample record is flagged for review so the "Requiring Verification"
# card can be demonstrated.
DEMO_PENDING = {"DEMO-PRJ-0001"}


def register_commands(app):
    @app.cli.command("init-db")
    def init_db():
        """Create missing tables. Never drops tables or deletes data."""
        from .database import describe_database, init_database

        summary = init_database(app)
        click.echo(f"Database: {describe_database(app.config['SQLALCHEMY_DATABASE_URI'])}")
        click.echo("Tables: " + ", ".join(summary["tables"]))

    @app.cli.command("create-admin")
    @click.option("--username", prompt="Administrator username")
    @click.password_option(prompt="Password (at least 12 characters)")
    def create_admin_command(username, password):
        """Create an administrator account."""
        from .auth import create_admin

        try:
            user = create_admin(username, password)
        except ValueError as error:
            raise click.ClickException(str(error)) from error
        click.echo(f"Administrator '{user.username}' created.")

    @app.cli.command("reset-admin-password")
    @click.option("--username", prompt="Administrator username")
    @click.password_option(prompt="New password (at least 12 characters)")
    def reset_admin_password(username, password):
        """Set a new password and sign out that administrator everywhere."""
        from .auth import normalize_username, set_password
        from .models import AdminUser

        user = AdminUser.query.filter_by(username=normalize_username(username)).first()
        if user is None:
            raise click.ClickException(f"No administrator named '{username}'.")
        try:
            set_password(user, password)
        except ValueError as error:
            raise click.ClickException(str(error)) from error
        click.echo(f"Password for '{user.username}' updated. Existing sessions were signed out.")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Add fictional sample equipment (skips rows that already exist)."""
        added = 0
        for asset_id, name, maker, model, serial, department, registered in DEMO_EQUIPMENT:
            exists = Equipment.query.filter(
                (Equipment.asset_id == asset_id) | (Equipment.serial_number == serial)
            ).first()
            if exists:
                continue
            db.session.add(
                Equipment(
                    asset_id=asset_id,
                    equipment_name=name,
                    manufacturer=maker,
                    model=model,
                    serial_number=serial,
                    department=department,
                    registration_date=date.fromisoformat(registered),
                    status=(
                        Equipment.STATUS_PENDING
                        if asset_id in DEMO_PENDING
                        else Equipment.STATUS_VERIFIED
                    ),
                )
            )
            added += 1
        db.session.commit()  # one transaction: all sample rows or none
        click.echo(f"Added {added} sample equipment record(s).")

    @app.cli.command("remove-demo")
    def remove_demo():
        """Delete the fictional sample equipment (Asset IDs starting with DEMO-)."""
        removed = Equipment.query.filter(Equipment.asset_id.startswith(DEMO_PREFIX)).delete(
            synchronize_session=False
        )
        db.session.commit()
        click.echo(f"Removed {removed} sample equipment record(s).")

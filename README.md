# COMP 3005 Fitness Club Management System

A Python command-line application backed by PostgreSQL and SQLAlchemy. Members manage fitness records and book activities, trainers manage their availability and view their schedules, and administrative staff manage room bookings and group classes.

Demo Link: https://vimeo.com/1253462578?share=copy&fl=sv&fe=ci

## Setup

Use Python 3.11 or later and PostgreSQL 14 or later.

### 1. Clone the Repository

```bash
git clone https://github.com/eshalkashif1/COMP3005-Final-Project.git
cd COMP3005-Final-Project
```

Run the remaining commands from this directory.

### 2. Install Dependencies

Create and activate a virtual environment, then install the required Python libraries.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
```

### 3. Set Up the PostgreSQL Database

1. Open pgAdmin 4 and connect to your PostgreSQL server.
2. Right-click **Databases**, choose **Create → Database**, and name the database `health-and-fitness-club`.
3. Copy the environment template from the project root.

   ```bash
   cp .env.example .env
   ```

4. Open `.env` and replace the placeholders with your PostgreSQL login. Adjust the host and port if your server uses different settings.

   ```dotenv
   DATABASE_URL=postgresql+psycopg://YOUR_USER:YOUR_PASSWORD@localhost:5432/fitness_club
   ```

   Git ignores `.env`.

5. Create the tables, view, and triggers, then load the demo data.

   ```bash
   python3 -m app.db
   python3 -m app.insert_sample_data
   ```

After seeding a fresh database, you should have three members, three trainers, three staff accounts, and three rooms, along with sample activities and fitness records. Initialization creates missing tables and leaves existing column definitions and data intact.

## Run the CLI

```bash
python -m app.cli
```
The application will connect to the database and display the following menu:

```bash
Health and Fitness Club
1. Register as a new member
2. Continue as a member
3. Continue as a trainer
4. Continue as an admin
0. Exit

Choice:
```
Enter a number from 0 to 4 to perform the corresponding operation.

## User Operations

Member:
    - User Registration
    - Profile Management
    - Health History
    - PT Scheduling
    - Group Class Registration

Trainer:
    - Set Availability
    - Schedule View
    - Member Lookup


Administrative Staff:
    - Room Booking
    - Class Management

## Run the tests

With `DATABASE_URL` pointing to a PostgreSQL development database, run:

```bash
python -m unittest discover -s tests -v
```

The tests create temporary schemas in the configured database and roll back their changes afterward. The database login needs permission to create schemas.

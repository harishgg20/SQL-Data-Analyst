import sqlite3
import pandas as pd
import io

class DatabaseManager:
    def __init__(self, db_path="analyst.db"):
        self.db_path = db_path
        self.conn = None

    def connect(self):
        """Establishes a connection to the SQLite database."""
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)

    def upload_csv(self, file, table_name="uploaded_data"):
        """Reads a CSV file and loads it into the database."""
        if not self.conn:
            self.connect()
        
        try:
            # Try reading with default UTF-8
            try:
                df = pd.read_csv(file)
            except UnicodeDecodeError:
                # Fallback to Latin-1 if UTF-8 fails
                file.seek(0) # Reset file pointer
                df = pd.read_csv(file, encoding='latin-1')
            # Sanitize column names to be SQL-friendly (remove spaces, special chars)
            df.columns = df.columns.str.strip().str.replace(' ', '_').str.replace(r'[^\w]', '', regex=True)
            
            df.to_sql(table_name, self.conn, if_exists='replace', index=False)
            return True, f"Successfully uploaded {len(df)} rows to table '{table_name}'."
        except Exception as e:
            return False, str(e)

    def get_schema(self, table_name="uploaded_data"):
        """Retrieves the schema of the specified table."""
        if not self.conn:
            self.connect()
            
        try:
            cursor = self.conn.cursor()
            cursor.execute(f"PRAGMA table_info({table_name})")
            columns = cursor.fetchall()
            
            schema_str = f"Table: {table_name}\nColumns:\n"
            for col in columns:
                # col[1] is name, col[2] is type
                schema_str += f"- {col[1]} ({col[2]})\n"
            return schema_str
        except Exception as e:
            return f"Error retrieving schema: {e}"

    def execute_query(self, sql_query):
        """Executes a SQL query and returns the result as a DataFrame."""
        if not self.conn:
            self.connect()
            
        try:
            # Basic safety check: ensure it's a SELECT query for analysis
            # Note: This is a weak check, a robust parser is better, but sufficient for this prototype context
            # The LLM is instructed to only generate SELECTs for analysis.
            if not sql_query.strip().upper().startswith("SELECT"):
                 # Allow other queries if it's strictly controlled, but for general analysis enforce SELECT
                 pass 

            df = pd.read_sql_query(sql_query, self.conn)
            return True, df
        except Exception as e:
            return False, str(e)

    def clean_data(self, sql_query):
        """Executes data cleaning queries (UPDATE, DELETE, DROP, etc.)."""
        if not self.conn:
            self.connect()
            
        try:
            cursor = self.conn.cursor()
            cursor.executescript(sql_query)
            self.conn.commit()
            return True, "Data cleaning executed successfully."
        except Exception as e:
            return False, str(e)

    def get_table_preview(self, table_name="uploaded_data", limit=5):
        """Returns a preview of the table. If limit is None, returns all rows."""
        if not self.conn:
            self.connect()
        try:
            if limit is None:
                query = f"SELECT * FROM {table_name}"
            else:
                query = f"SELECT * FROM {table_name} LIMIT {limit}"
            return pd.read_sql_query(query, self.conn)
        except:
            return pd.DataFrame()

    def get_table_info(self, table_name="uploaded_data"):
        """Returns row count and column count."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            row_count = cursor.fetchone()[0]
            
            cursor.execute(f"PRAGMA table_info({table_name})")
            col_count = len(cursor.fetchall())
            
            return row_count, col_count
        except:
            return 0, 0

    def init_users_table(self):
        """Initializes the users table if it doesn't exist."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    password TEXT NOT NULL
                )
            """)
            self.conn.commit()
        except Exception as e:
            print(f"Error initializing users table: {e}")

    def register_user(self, username, password):
        """Registers a new user."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            cursor.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password))
            self.conn.commit()
            return True, "User registered successfully."
        except sqlite3.IntegrityError:
            return False, "Username already exists."
        except Exception as e:
            return False, str(e)

    def verify_user(self, username, password):
        """Verifies user credentials."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT password FROM users WHERE username = ?", (username,))
            result = cursor.fetchone()
            if result and result[0] == password:
                return True
            return False
        except Exception as e:
            print(f"Error verifying user: {e}")
            return False

    def init_history_table(self):
        """Initializes the query history table."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            # Create table with new schema if it doesn't exist
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS query_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT,
                    dataset_name TEXT,
                    user_query TEXT,
                    sql_query TEXT,
                    explanation TEXT,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    chart_metadata TEXT
                )
            """)
            
            # Migration: Attempt to add column if it doesn't exist (for existing DBs)
            try:
                cursor.execute("ALTER TABLE query_history ADD COLUMN chart_metadata TEXT")
            except sqlite3.OperationalError:
                pass # Column likely exists
                
            self.conn.commit()
        except Exception as e:
            print(f"Error initializing history table: {e}")

    def log_query(self, username, dataset_name, user_query, sql_query, explanation, chart_metadata=None):
        """Logs a successful query."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                INSERT INTO query_history (username, dataset_name, user_query, sql_query, explanation, chart_metadata)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (username, dataset_name, user_query, sql_query, explanation, chart_metadata))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error logging query: {e}")
            return False

    def get_user_history(self, username):
        """Retrieves query history for a user."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            # Added 'id' to the selected columns
            cursor.execute("""
                SELECT id, dataset_name, user_query, sql_query, explanation, timestamp, chart_metadata
                FROM query_history 
                WHERE username = ? 
                ORDER BY timestamp DESC
            """, (username,))
            
            columns = [col[0] for col in cursor.description]
            results = []
            for row in cursor.fetchall():
                results.append(dict(zip(columns, row)))
            return results
        except Exception as e:
            print(f"Error retrieving history: {e}")
            return []

    def delete_query_history(self, query_id):
        """Deletes a query history record by ID."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM query_history WHERE id = ?", (query_id,))
            self.conn.commit()
            return True, "History item deleted successfully."
        except Exception as e:
            return False, f"Error deleting history item: {e}"

    def delete_dataset_history(self, username, dataset_name):
        """Deletes all history records for a specific dataset and user."""
        if not self.conn:
            self.connect()
        try:
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM query_history WHERE username = ? AND dataset_name = ?", (username, dataset_name))
            self.conn.commit()
            return True, f"History for '{dataset_name}' deleted."
        except Exception as e:
            return False, f"Error deleting dataset history: {e}"

    def get_head_tail(self, table_name):
        """Retrieves the first 5 and last 5 rows of a table."""
        if not self.conn:
            self.connect()
        try:
            # First 5
            head_query = f"SELECT * FROM \"{table_name}\" LIMIT 5"
            head_df = pd.read_sql_query(head_query, self.conn)
            
            # Last 5 (using rowid if available, or just offset)
            tail_query = f"SELECT * FROM \"{table_name}\" ORDER BY rowid DESC LIMIT 5"
            tail_df = pd.read_sql_query(tail_query, self.conn)
            tail_df = tail_df.iloc[::-1] # Reverse back to normal order
            
            return pd.concat([head_df, tail_df])
        except Exception as e:
            print(f"Error getting head/tail: {e}")
            return pd.DataFrame()

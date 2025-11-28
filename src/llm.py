import google.generativeai as genai
import os
import json

class GeminiClient:
    def __init__(self, api_key):
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('gemini-2.0-flash-lite')

    def generate_sql(self, question, schema):
        """Generates a SQL query based on the natural language question and schema."""
        prompt = f"""
        You are an expert SQL Analyst. Your task is to convert the following natural language question into a valid SQL query for a SQLite database.
        
        Schema:
        {schema}
        
        Question: {question}
        
        Rules:
        1. Return ONLY the SQL query. Do not include markdown formatting (like ```sql), explanations, or any other text.
        2. The query must be a SELECT statement.
        3. Use the table name provided in the schema.
        4. If the question cannot be answered with the given schema, return "ERROR: Cannot answer this question with the available data."
        """
        
        import time
        import random
        
        retries = 3
        base_delay = 2
        
        for attempt in range(retries):
            try:
                response = self.model.generate_content(prompt)
                sql = response.text.strip()
                # Remove markdown code blocks if present
                if sql.startswith("```sql"):
                    sql = sql[6:]
                if sql.startswith("```"):
                    sql = sql[3:]
                if sql.endswith("```"):
                    sql = sql[:-3]
                return sql.strip()
            except Exception as e:
                error_str = str(e)
                if "429" in error_str and attempt < retries - 1:
                    # Exponential backoff + jitter
                    delay = (base_delay * (2 ** attempt)) + random.uniform(0, 1)
                    time.sleep(delay)
                    continue
                return f"ERROR: Error generating SQL: {e}"

    def generate_cleaning_sql(self, instruction, schema):
        """Generates SQL for data cleaning based on instructions."""
        prompt = f"""
        You are a Data Engineer. Convert the following data cleaning instruction into a SQLite SQL query.
        
        Schema:
        {schema}
        
        Instruction: {instruction}
        
        Rules:
        1. Return ONLY the SQL query. No markdown, no explanation.
        2. You can use DELETE, UPDATE, or CREATE TABLE AS SELECT.
        3. Be careful with data modification.
        """
        
        try:
            response = self.model.generate_content(prompt)
            sql = response.text.strip()
             # Remove markdown code blocks if present
            if sql.startswith("```sql"):
                sql = sql[6:]
            if sql.startswith("```"):
                sql = sql[3:]
            if sql.endswith("```"):
                sql = sql[:-3]
            return sql.strip()
        except Exception as e:
            return f"Error generating cleaning SQL: {e}"

    def explain_result(self, question, result_df):
        """Generates a natural language explanation of the query result."""
        data_summary = result_df.to_string(index=False, max_rows=10)
        
        prompt = f"""
        Question: {question}
        
        Data Result (first few rows):
        {data_summary}
        
        Provide a concise, natural language answer to the question based on the data result.
        """
        
        try:
            response = self.model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            return "Could not generate explanation."

    def suggest_chart(self, question, result_df):
        """
        Analyzes the question and result to suggest a chart type and columns.
        Returns a JSON string: {"chart_type": "bar|line|scatter|pie", "x": "column_name", "y": "column_name"}
        """
        if result_df.empty:
            return None
            
        columns = list(result_df.columns)
        data_sample = result_df.head(3).to_string()
        
        prompt = f"""
        Question: {question}
        Columns: {columns}
        Data Sample:
        {data_sample}
        
        Suggest the best chart to visualize this data.
        Return ONLY a JSON object with keys: "chart_type" (one of: bar, line, scatter, pie, histogram, boxplot, map, violin, swarm, strip, kde, area, heatmap, count, regplot, none), "x" (column for x-axis), "y" (column for y-axis).
        
        CRITICAL RULES:
        1. ONLY suggest a chart if the user explicitly asks for a specific chart type (e.g., 'bar chart', 'plot', 'map', 'histogram', 'visualize') in the Question. If the user does not explicitly ask for a visualization, return "chart_type": "none".
        2. Use EXACT column names from the provided list. Do not invent names.
        3. "chart_type" should be "none" if the data is not suitable for visualization (e.g., single number, text list).
        4. For "bar" charts, 'x' should be categorical and 'y' should be numeric.
        5. For "line" charts, 'x' should be time/sequence and 'y' should be numeric.
        6. For "map" charts, YOU MUST SELECT THIS if the data contains latitude and longitude columns (look for names like 'lat', 'latitude', 'lon', 'longitude') AND the user asked for a map/location plot. 'x' MUST be the Latitude column and 'y' MUST be the Longitude column.
        7. For "heatmap", use it for correlation matrices or 2D density.
        8. For "violin", "swarm", "strip", "boxplot", use them for comparing distributions across categories.
        9. For "kde", "histogram", use them for single variable distribution.
        10. If multiple numeric columns exist for 'y', pick the most relevant one.
        """
        
        try:
            response = self.model.generate_content(prompt)
            text = response.text.strip()
            if text.startswith("```json"):
                text = text[7:]
            if text.startswith("```"):
                text = text[3:]
            if text.endswith("```"):
                text = text[:-3]
            return json.loads(text.strip())
        except Exception as e:
            return None

    def describe_dataset(self, df_preview):
        """Generates a brief description of the dataset."""
        if df_preview.empty:
            return "Description unavailable (dataset not loaded)."
            
        prompt = f"""
        Here is a text sample of a dataset:
        
        {df_preview.to_string(index=False)}
        
        Provide a concise description (2-3 sentences) of what this dataset appears to be about, identifying the key entities and metrics.
        """
        try:
            response = self.model.generate_content(prompt)
            return response.text
        except Exception as e:
            return "Could not generate description."

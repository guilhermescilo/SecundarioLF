import pandas as pd
import requests
import os
from datetime import datetime, timedelta

CACHE_FILE = 'selic_history.parquet'
BCB_API_URL = 'http://api.bcb.gov.br/dados/serie/bcdata.sgs.{}/dados?formato=json&dataInicial={}&dataFinal={}'
SERIES_ID = 1178  # Taxa de juros - Selic anualizada base 252

def load_local_history():
    """
    Loads the local parquet history file.
    Returns an empty DataFrame if file doesn't exist.
    """
    if os.path.exists(CACHE_FILE):
        try:
            return pd.read_parquet(CACHE_FILE)
        except Exception as e:
            print(f"Error loading cache file: {e}. Starting fresh.")
            return pd.DataFrame()
    return pd.DataFrame()

def save_local_history(df):
    """
    Saves the DataFrame to the local parquet file.
    """
    try:
        df.to_parquet(CACHE_FILE)
        print(f"History saved to {CACHE_FILE}")
    except Exception as e:
        print(f"Error saving cache file: {e}")

def fetch_chunk(start_date_str, end_date_str):
    """
    Helper to fetch a specific chunk of dates.
    """
    url = BCB_API_URL.format(SERIES_ID, start_date_str, end_date_str)
    print(f"Fetching data from BCB: {url}")
    try:
        response = requests.get(url)
        response.raise_for_status()
        data = response.json()
        if not data:
            return pd.DataFrame()
        return pd.DataFrame(data)
    except Exception as e:
        print(f"Error fetching chunk {start_date_str}-{end_date_str}: {e}")
        return pd.DataFrame()

def fetch_selic_from_bcb(start_date, end_date):
    """
    Fetches Selic data from BCB API.
    Handles the 10-year limit by splitting requests if necessary.
    Dates are strings 'dd/mm/yyyy'.
    """
    # Convert to datetime objects for calculation
    dt_start = datetime.strptime(start_date, '%d/%m/%Y')
    dt_end = datetime.strptime(end_date, '%d/%m/%Y')
    
    all_dfs = []
    
    current_start = dt_start
    while current_start <= dt_end:
        # Define chunk end (max 9 years to be safe, e.g. 3000 days)
        # 10 years is approx 3650 days.
        current_end = current_start + timedelta(days=3600)
        
        if current_end > dt_end:
            current_end = dt_end
            
        s_str = current_start.strftime('%d/%m/%Y')
        e_str = current_end.strftime('%d/%m/%Y')
        
        df_chunk = fetch_chunk(s_str, e_str)
        if not df_chunk.empty:
            all_dfs.append(df_chunk)
            
        # Move to next day after current_end
        current_start = current_end + timedelta(days=1)

    if not all_dfs:
        return pd.DataFrame()
        
    return pd.concat(all_dfs, ignore_index=True)

def get_selic_history():
    """
    Main function to get the full Selic history.
    Updates local cache with missing data.
    """
    # 1. Load Local
    df_local = load_local_history()
    
    # 2. Determine needed range
    today = datetime.now().date()
    today_str = today.strftime('%d/%m/%Y')
    
    start_date_query = '01/01/2010'
    
    if not df_local.empty:
        # Ensure 'data' column is datetime
        if not pd.api.types.is_datetime64_any_dtype(df_local['data']):
             df_local['data'] = pd.to_datetime(df_local['data'])
             
        last_date = df_local['data'].max().date()
        
        if last_date >= today:
            print("Local data is up to date.")
            return df_local
            
        # Start from next day
        start_date = last_date + timedelta(days=1)
        start_date_query = start_date.strftime('%d/%m/%Y')
    
    # 3. Fetch Data
    # Check if start > end (can happen if run same day)
    dt_start_check = datetime.strptime(start_date_query, '%d/%m/%Y').date()
    if dt_start_check > today:
        return df_local

    print(f"Need to fetch from {start_date_query} to {today_str}")
    df_new = fetch_selic_from_bcb(start_date_query, today_str)
    
    if df_new.empty:
        print("No new data fetched.")
        return df_local if not df_local.empty else None

    # 4. Process New Data
    df_new['data'] = pd.to_datetime(df_new['data'], format='%d/%m/%Y')
    df_new['valor'] = pd.to_numeric(df_new['valor'], errors='coerce')
    
    # 5. Merge
    if not df_local.empty:
        # Concatenate
        df_final = pd.concat([df_local, df_new])
        # Drop duplicates based on date
        df_final = df_final.drop_duplicates(subset=['data'], keep='last')
    else:
        df_final = df_new
        
    # 6. Recalculate Factor
    # Formula: (1 + taxa/100)^(1/252)
    # Series 1178 is annualized %. e.g. 10.75
    df_final = df_final.sort_values('data')
    df_final['fator_diario'] = (1 + df_final['valor'] / 100) ** (1/252)
    
    # 7. Save
    save_local_history(df_final)
    
    return df_final

if __name__ == '__main__':
    df = get_selic_history()
    if df is not None:
        print("\nSelic History Head:")
        print(df.head())
        print("\nSelic History Tail:")
        print(df.tail())

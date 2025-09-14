import yfinance as yf
import pandas as pd
from datetime import date, timedelta

# Define the date range for the last year
end_date = date.today()
start_date = end_date - timedelta(days=365)

# Fetch Nifty 50 data
nifty_data = yf.download(tickers="^NSEI",
                         start=start_date,
                         end=end_date)

# Calculate the differences
nifty_data['High-Low'] = nifty_data['High'] - nifty_data['Low']
nifty_data['Open-Close'] = nifty_data['Open'] - nifty_data['Close']

# Save the data to a CSV file
nifty_data.to_csv('nifty50_data.csv')

# Print the last 5 rows of the DataFrame
print(nifty_data.tail())

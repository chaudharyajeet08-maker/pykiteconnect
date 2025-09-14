#!/usr/bin/env python3

import logging
import sys
from datetime import date, timedelta
from kiteconnect import KiteConnect, KiteTicker

logging.basicConfig(level=logging.INFO)


class KiteApp:
    """
    Handles the connection to the Kite Connect API, including authentication
    and basic account information.
    """
    def __init__(self, api_key, api_secret):
        self.api_key = api_key
        self.api_secret = api_secret
        self.kite = KiteConnect(api_key=self.api_key)
        self.access_token = None

    def authenticate(self):
        """
        Authenticates the user and gets the access token.
        """
        print("\n--- Authentication ---")
        print(f"Please go to this URL to login: {self.kite.login_url()}")

        try:
            request_token = input("Enter the request_token from the redirect URL: ")
        except (KeyboardInterrupt, EOFError):
            print("\nExiting.")
            sys.exit(0)

        try:
            data = self.kite.generate_session(request_token, api_secret=self.api_secret)
            self.access_token = data["access_token"]
            self.kite.set_access_token(self.access_token)
            print("Authentication successful!")
        except Exception as e:
            print(f"Authentication failed: {e}")
            sys.exit(1)

    def display_account_info(self):
        """
        Fetches and displays user's profile and funds.
        """
        try:
            print("\n--- Account Information ---")
            profile = self.kite.profile()
            print(f"User: {profile.get('user_name', 'N/A')} ({profile.get('email', 'N/A')})")

            margins = self.kite.margins()
            print("\nFunds:")
            if 'equity' in margins and margins['equity'] is not None:
                print(f"  Equity Available: {margins['equity']['available']['live_balance']}")
            if 'commodity' in margins and margins['commodity'] is not None:
                print(f"  Commodity Available: {margins['commodity']['available']['live_balance']}")

        except Exception as e:
            print(f"\nError fetching account information: {e}")


class BaseStrategy:
    """
    Abstract base class for all trading strategies.
    """
    def __init__(self, kite_app):
        self.kite_app = kite_app
        self.kite = kite_app.kite
        self.ticker = None

    def run(self):
        """Main method to run the strategy logic."""
        raise NotImplementedError

    def on_ticks(self, ws, ticks):
        """Callback for receiving ticks."""
        raise NotImplementedError

    def on_connect(self, ws, response):
        """Callback for successful WebSocket connection."""
        raise NotImplementedError

    def on_close(self, ws, code, reason):
        """Callback for WebSocket connection close."""
        logging.info(f"WebSocket connection closed: {code} - {reason}")


class NiftyBankniftyStrategy(BaseStrategy):
    """
    Implements the user-defined Nifty options strategy.
    """
    def __init__(self, kite_app):
        super().__init__(kite_app)
        self.name = "Nifty Premium-Based Options Strategy"
        self.open_positions = []
        self.portfolio_stop_loss = 0
        self.short_call_option = None
        self.hedge_call_option = None
        self.live_ltp = {}
        self.has_averaged_up = False

    def _get_nearest_weekly_expiry(self, underlying="NIFTY"):
        """Finds the nearest weekly expiry date for a given underlying."""
        today = date.today()

        # Get all instruments for NFO
        instruments = self.kite.instruments("NFO")

        # Filter for the underlying's options
        nifty_options = [i for i in instruments if i['name'] == underlying and i['segment'] == 'NFO-OPT']

        # Get all unique expiry dates
        expiry_dates = sorted(list(set([opt['expiry'] for opt in nifty_options])))

        # Find the nearest expiry date after today
        for expiry in expiry_dates:
            if expiry.date() >= today:
                logging.info(f"Nearest weekly expiry for {underlying} found: {expiry.date()}")
                return expiry.date()

        logging.error(f"Could not find a suitable expiry date for {underlying}.")
        return None

    def find_option_by_premium(self, target_premium, contract_type, expiry_date, underlying="NIFTY", premium_range_mult=0.1):
        """
        Finds the option with the premium closest to the target premium.
        """
        logging.info(f"Finding {contract_type} option for {underlying} with premium close to {target_premium} for expiry {expiry_date}")

        # Get all NFO instruments
        instruments = self.kite.instruments("NFO")

        # Filter for options of the given underlying, expiry, and type
        options = [
            i for i in instruments if
            i['name'] == underlying and
            i['instrument_type'] == contract_type and
            i['expiry'].date() == expiry_date
        ]

        if not options:
            logging.error(f"No {contract_type} options found for {underlying} with expiry {expiry_date}")
            return None

        instrument_tokens = [opt['instrument_token'] for opt in options]

        try:
            quotes = self.kite.quote(instrument_tokens)
        except Exception as e:
            logging.error(f"Error fetching quotes for options: {e}")
            return None

        best_match = None
        min_diff = float('inf')

        for opt in options:
            token = str(opt['instrument_token'])
            if token in quotes and quotes[token]['last_price'] > 0:
                ltp = quotes[token]['last_price']
                diff = abs(ltp - target_premium)

                if diff < min_diff:
                    min_diff = diff
                    best_match = opt
                    best_match['ltp'] = ltp

        if best_match and min_diff <= (target_premium * premium_range_mult):
             return best_match
        else:
            if best_match:
                logging.warning(f"No option found within {premium_range_mult*100}% range of target premium {target_premium}. Closest match: {best_match.get('tradingsymbol')} with LTP {best_match.get('ltp')}")
            else:
                logging.warning(f"No options with valid LTP found for {underlying} {contract_type} on {expiry_date}")
            return None

    def _place_order(self, tradingsymbol, quantity, transaction_type):
        """A wrapper for placing orders with error handling."""
        try:
            order_id = self.kite.place_order(
                tradingsymbol=tradingsymbol,
                exchange=self.kite.EXCHANGE_NFO,
                transaction_type=transaction_type,
                quantity=quantity,
                variety=self.kite.VARIETY_REGULAR,
                order_type=self.kite.ORDER_TYPE_MARKET,
                product=self.kite.PRODUCT_MIS,  # Intraday
            )
            logging.info(f"Order placed successfully for {quantity} {tradingsymbol}. Order ID: {order_id}")
            return order_id
        except Exception as e:
            logging.error(f"Error placing order for {quantity} {tradingsymbol}: {e}")
            return None

    def on_connect(self, ws, response):
        """Callback for successful WebSocket connection."""
        logging.info("WebSocket connected. Subscribing to ticks for open positions.")
        tokens = [pos['instrument_token'] for pos in self.open_positions]
        ws.subscribe(tokens)
        ws.set_mode(ws.MODE_FULL, tokens)

    def on_ticks(self, ws, ticks):
        """Callback for receiving ticks."""
        logging.debug(f"Ticks received: {ticks}")
        # Update LTP for all our instruments
        for tick in ticks:
            self.live_ltp[tick['instrument_token']] = tick['last_price']

        # --- P&L Calculation ---
        total_pnl = self._calculate_pnl()
        if total_pnl is not None:
            print(f"Total P&L: {total_pnl: .2f}", end='\r')

        # --- Portfolio Stop-Loss Check ---
        if total_pnl is not None and total_pnl <= -self.portfolio_stop_loss:
            print(f"\nPORTFOLIO STOP-LOSS HIT! P&L: {total_pnl:.2f}")
            self._square_off_all_positions()
            self.ticker.stop()
            return

        # --- Averaging-Up Condition Check ---
        if not self.has_averaged_up:
            short_call_token = self.short_call_option['instrument_token']
            if short_call_token in self.live_ltp:
                short_call_ltp = self.live_ltp[short_call_token]
                if short_call_ltp >= 50:
                    print(f"\nAVERAGING-UP CONDITION HIT! Short call premium is now {short_call_ltp:.2f}")
                    self._average_up()
                    self.has_averaged_up = True # Ensure this runs only once

    def _calculate_pnl(self):
        """Calculates the total Profit/Loss for all open positions."""
        total_pnl = 0
        for pos in self.open_positions:
            if pos['instrument_token'] in self.live_ltp:
                ltp = self.live_ltp[pos['instrument_token']]
                pnl = (ltp - pos['entry_price']) * pos['quantity']
                if pos['transaction_type'] == self.kite.TRANSACTION_TYPE_SELL:
                    pnl = -pnl
                total_pnl += pnl
            else:
                # LTP not received yet for this instrument
                return None
        return total_pnl

    def _square_off_all_positions(self):
        """Squares off all open positions."""
        logging.info("SQUARING OFF ALL POSITIONS...")
        # To avoid modifying the list while iterating, we create a copy
        for pos in list(self.open_positions):
            opposite_transaction_type = (self.kite.TRANSACTION_TYPE_BUY
                                         if pos['transaction_type'] == self.kite.TRANSACTION_TYPE_SELL
                                         else self.kite.TRANSACTION_TYPE_SELL)
            self._place_order(
                tradingsymbol=pos['tradingsymbol'],
                quantity=pos['quantity'],
                transaction_type=opposite_transaction_type
            )
        print("All square-off orders placed.")
        self.open_positions.clear()

    def _average_up(self):
        """Executes the averaging up logic."""
        logging.info("Executing averaging up logic...")

        lot_size_nifty = self.short_call_option['lot_size']

        # 1. Sell two more lots of the original short call
        logging.info("Selling 2 more lots of original short call...")
        qty_to_add = 2 * lot_size_nifty
        order_id_add = self._place_order(
            tradingsymbol=self.short_call_option['tradingsymbol'],
            quantity=qty_to_add,
            transaction_type=self.kite.TRANSACTION_TYPE_SELL
        )
        if order_id_add:
            # Update the position in our tracker
            for pos in self.open_positions:
                if pos['instrument_token'] == self.short_call_option['instrument_token']:
                    # A more sophisticated averaging would re-calculate the entry price
                    pos['quantity'] += qty_to_add
                    logging.info(f"Updated position: {pos}")
                    break

        # 2. Find and sell a new call option near Rs 30
        logging.info("Finding and selling a new call option near Rs 30...")
        nearest_expiry = self._get_nearest_weekly_expiry()
        if not nearest_expiry:
            logging.error("Cannot average up: Could not find nearest expiry.")
            return

        new_short_option = self.find_option_by_premium(
            target_premium=30, contract_type="CE", expiry_date=nearest_expiry
        )

        if new_short_option:
            new_short_qty = 2 * new_short_option['lot_size']
            order_id_new = self._place_order(
                tradingsymbol=new_short_option['tradingsymbol'],
                quantity=new_short_qty,
                transaction_type=self.kite.TRANSACTION_TYPE_SELL
            )
            if order_id_new:
                # Add this new position to our tracker
                new_pos = {
                    "tradingsymbol": new_short_option['tradingsymbol'],
                    "instrument_token": new_short_option['instrument_token'],
                    "quantity": new_short_qty,
                    "entry_price": new_short_option['ltp'],
                    "transaction_type": self.kite.TRANSACTION_TYPE_SELL
                }
                self.open_positions.append(new_pos)
                logging.info(f"Added new short position: {new_pos}")

                # Subscribe to the new instrument's ticks
                self.ticker.subscribe([new_short_option['instrument_token']])
                self.ticker.set_mode(self.ticker.MODE_FULL, [new_short_option['instrument_token']])
                logging.info(f"Subscribed to new instrument: {new_short_option['tradingsymbol']}")
        else:
            logging.error("Could not find a new short option to average up.")

    def run(self):
        """
        Executes the strategy.
        """
        print(f"\n--- Starting Strategy: {self.name} ---")

        # --- 1. Fetch NIFTY 50 instrument token ---
        nifty_token = None
        try:
            instruments = self.kite.instruments("INDICES")
            for instrument in instruments:
                if instrument["tradingsymbol"] == "NIFTY 50":
                    nifty_token = instrument['instrument_token']
                    break
            if nifty_token:
                logging.info(f"NIFTY 50 instrument token: {nifty_token}")
            else:
                print("Could not find NIFTY 50 instrument token.")
                return
        except Exception as e:
            print(f"Error fetching NIFTY 50 instrument token: {e}")
            return

        # --- 2. Get previous day's close ---
        to_date = date.today() - timedelta(days=1)
        from_date = to_date - timedelta(days=5)
        prev_day_close = None
        try:
            historical_data = self.kite.historical_data(nifty_token, from_date.strftime('%Y-%m-%d'), to_date.strftime('%Y-%m-%d'), "day")
            if not historical_data:
                print("Could not fetch historical data for NIFTY 50. It might be a weekend or holiday.")
                return
            prev_day_close = historical_data[-1]['close']
            logging.info(f"NIFTY 50 previous day's close: {prev_day_close}")
        except Exception as e:
            print(f"Error fetching historical data: {e}")
            return

        # --- 3. Get today's open ---
        today_open = None
        try:
            quote = self.kite.quote(nifty_token)
            today_open = quote[str(nifty_token)]['ohlc']['open']
            logging.info(f"NIFTY 50 today's open: {today_open}")
        except Exception as e:
            print(f"Error fetching quote data: {e}")
            return

        # --- 4. Check the entry condition ---
        if today_open > prev_day_close:
            print(f"Entry condition MET: NIFTY open ({today_open}) > Previous close ({prev_day_close}).")
        else:
            print(f"Entry condition NOT MET: NIFTY open ({today_open}) <= Previous close ({prev_day_close}). Stopping strategy.")
            return

        # --- 5. Calculate portfolio stop-loss ---
        try:
            margins = self.kite.margins()
            portfolio_value = margins['equity']['net']
            self.portfolio_stop_loss = portfolio_value * 0.02
            print(f"Portfolio Value: {portfolio_value:.2f}")
            print(f"Portfolio Stop-Loss (2%): -{self.portfolio_stop_loss:.2f}")
        except Exception as e:
            print(f"Error fetching margins or calculating stop-loss: {e}")
            return

        print("\n--- 6. Finding options contracts ---")
        nearest_expiry = self._get_nearest_weekly_expiry()
        if not nearest_expiry:
            print("Could not determine the nearest weekly expiry. Stopping strategy.")
            return

        # Find the short call option (~₹30 premium)
        self.short_call_option = self.find_option_by_premium(
            target_premium=30, contract_type="CE", expiry_date=nearest_expiry
        )
        if not self.short_call_option:
            print("Could not find a suitable call option with premium near ₹30. Stopping strategy.")
            return
        print(f"Found short call option: {self.short_call_option['tradingsymbol']} with LTP {self.short_call_option['ltp']:.2f}")

        # Find the hedge call option (premium between ₹1 and ₹2)
        self.hedge_call_option = self.find_option_by_premium(
            target_premium=1.5, contract_type="CE", expiry_date=nearest_expiry, premium_range_mult=0.5
        )
        if not self.hedge_call_option:
            print("Could not find a suitable hedge call option with premium near ₹1-2. Stopping strategy.")
            return
        print(f"Found hedge call option: {self.hedge_call_option['tradingsymbol']} with LTP {self.hedge_call_option['ltp']:.2f}")

        print("\n--- 7. Placing initial trades ---")

        # Get NIFTY lot size
        lot_size_nifty = self.short_call_option['lot_size']
        print(f"NIFTY Lot size is: {lot_size_nifty}")

        # Place the short call order
        short_call_qty = 2 * lot_size_nifty
        order_id_short = self._place_order(
            tradingsymbol=self.short_call_option['tradingsymbol'],
            quantity=short_call_qty,
            transaction_type=self.kite.TRANSACTION_TYPE_SELL
        )
        if not order_id_short:
            print("Failed to place short call order. Stopping strategy.")
            return

        # Using LTP as an approximation for entry price. For accurate P&L, you'd fetch order details.
        self.open_positions.append({
            "tradingsymbol": self.short_call_option['tradingsymbol'],
            "instrument_token": self.short_call_option['instrument_token'],
            "quantity": short_call_qty,
            "entry_price": self.short_call_option['ltp'],
            "transaction_type": self.kite.TRANSACTION_TYPE_SELL
        })

        # Place the hedge call order
        hedge_call_qty = 6 * lot_size_nifty
        order_id_hedge = self._place_order(
            tradingsymbol=self.hedge_call_option['tradingsymbol'],
            quantity=hedge_call_qty,
            transaction_type=self.kite.TRANSACTION_TYPE_BUY
        )
        if not order_id_hedge:
            print("Failed to place hedge call order. Cancelling placed orders and stopping.")
            # Attempt to cancel the successfully placed short order
            try:
                self.kite.cancel_order(variety=self.kite.VARIETY_REGULAR, order_id=order_id_short)
                print(f"Successfully cancelled order {order_id_short}")
            except Exception as e:
                print(f"CRITICAL: Failed to cancel order {order_id_short}. Please intervene manually. Error: {e}")
            return

        self.open_positions.append({
            "tradingsymbol": self.hedge_call_option['tradingsymbol'],
            "instrument_token": self.hedge_call_option['instrument_token'],
            "quantity": hedge_call_qty,
            "entry_price": self.hedge_call_option['ltp'],
            "transaction_type": self.kite.TRANSACTION_TYPE_BUY
        })

        print("\nInitial trades placed successfully.")
        logging.info(f"Open positions: {self.open_positions}")

        print("\n--- 8. Starting real-time monitoring ---")

        # Initialize KiteTicker
        self.ticker = KiteTicker(self.kite_app.api_key, self.kite_app.access_token)

        # Assign callbacks
        self.ticker.on_ticks = self.on_ticks
        self.ticker.on_connect = self.on_connect
        self.ticker.on_close = self.on_close

        # The connect call is blocking, so it will run indefinitely until stopped.
        print("Starting WebSocket connection... Press Ctrl+C to stop.")
        try:
            self.ticker.connect()
        except (KeyboardInterrupt, EOFError):
            print("\nManually stopped by user. Squaring off positions...")
            self._square_off_all_positions()
            self.ticker.close()
        except Exception as e:
            print(f"Error with WebSocket connection: {e}")
            self.ticker.close()


if __name__ == "__main__":
    # Note: For security reasons, it's better to use environment variables
    # or a configuration file to store your API key and secret.
    try:
        api_key_from_user = input("Enter your Kite API key: ")
        api_secret_from_user = input("Enter your Kite API secret: ")
    except (KeyboardInterrupt, EOFError):
        print("\nExiting.")
        sys.exit(0)

    # Initialize the main Kite application handler
    kite_app = KiteApp(api_key=api_key_from_user, api_secret=api_secret_from_user)

    # Authenticate and display basic account information
    kite_app.authenticate()
    kite_app.display_account_info()

    # Initialize and run the specific strategy
    strategy = NiftyBankniftyStrategy(kite_app)
    strategy.run()

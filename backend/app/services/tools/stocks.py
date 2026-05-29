import yfinance as yf
import logging
from typing import Dict, Any
from .base import BaseTool

logger = logging.getLogger("jarvis.tools.stocks")

class StockAnalysisTool(BaseTool):
    @property
    def name(self) -> str:
        return "get_stock_analysis"

    @property
    def description(self) -> str:
        return (
            "Fetches stock market metrics, computes moving averages (SMA20, SMA50), "
            "and returns technical trade indicators for a specific stock ticker symbol."
        )

    @property
    def parameters(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "ticker": {
                    "type": "string",
                    "description": "The stock ticker symbol (e.g. 'AAPL', 'TSLA', 'RELIANCE.NS')."
                }
            },
            "required": ["ticker"]
        }

    async def execute(self, **kwargs) -> Dict[str, Any]:
        ticker = kwargs.get("ticker", "").strip().upper()
        if not ticker:
            return {"status": "failed", "error": "No ticker symbol provided."}

        try:
            # yfinance fetch operates synchronously, run safely in thread or direct call
            stock = yf.Ticker(ticker)
            
            # Fetch latest info
            info = stock.info
            current_price = info.get("regularMarketPrice") or info.get("currentPrice") or info.get("previousClose")
            
            if not current_price:
                # Fallback to history close
                hist = stock.history(period="1d")
                if not hist.empty:
                    current_price = float(hist["Close"].iloc[-1])
                else:
                    return {"status": "failed", "error": f"Could not fetch pricing data for {ticker}."}

            # Fetch 60 days history to calculate SMA20 and SMA50
            history = stock.history(period="60d")
            
            sma20 = None
            sma50 = None
            trend = "Neutral"
            recommendation = "Hold / Monitor"

            if not history.empty and len(history) >= 20:
                closes = history["Close"]
                sma20 = float(closes.iloc[-20:].mean())
                if len(closes) >= 50:
                    sma50 = float(closes.iloc[-50:].mean())
                
                # Simple Technical Trend Logic
                if sma50:
                    if current_price > sma50 and current_price > sma20:
                        trend = "Bullish"
                        recommendation = "Buy / Accumulate (Price is trading above key moving averages)"
                    elif current_price < sma50 and current_price < sma20:
                        trend = "Bearish"
                        recommendation = "Sell / Avoid (Downward trajectory, trading below key moving averages)"
                    else:
                        trend = "Consolidating"
                        recommendation = "Neutral / Hold (Range bound trading)"
                else:
                    # Fallback to 20-day SMA only
                    if current_price > sma20:
                        trend = "Bullish (Short-term)"
                        recommendation = "Buy / Momentum"
                    else:
                        trend = "Bearish (Short-term)"
                        recommendation = "Hold / Wait"

            return {
                "status": "success",
                "ticker": ticker,
                "company_name": info.get("longName", ticker),
                "current_price": current_price,
                "currency": info.get("currency", "USD"),
                "market_cap": info.get("marketCap"),
                "pe_ratio": info.get("trailingPE"),
                "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
                "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
                "moving_averages": {
                    "sma20": sma20,
                    "sma50": sma50
                },
                "trade_signals": {
                    "trend": trend,
                    "recommendation": recommendation
                }
            }

        except Exception as e:
            logger.error(f"Stock analysis tool execution failed for {ticker}: {str(e)}")
            return {"status": "failed", "error": f"Failed to retrieve data for {ticker}: {str(e)}"}

from app.services.weather_forecast import current_weather
from app.services.tianditu import TiandituProvider

class WeatherService:
    @staticmethod
    async def get_current_weather(latitude, longitude, *, precise=False, home_assistant=False):
        return await current_weather(latitude, longitude, precise=precise, home_assistant=home_assistant)

    @staticmethod
    async def search_locations(keyword, city=None, limit=8):
        return await TiandituProvider.search(keyword, city=city, limit=limit)

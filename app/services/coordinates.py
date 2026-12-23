"""Coordinate provenance: unknown legacy values must never silently become WGS84."""
import math

def validate(latitude, longitude):
    if any(isinstance(v,bool) or not math.isfinite(float(v)) for v in [latitude,longitude]) or not -90<=float(latitude)<=90 or not -180<=float(longitude)<=180:
        raise ValueError('Invalid coordinates')
    return float(latitude),float(longitude)

def verified(spot):
    return getattr(spot,'coordinate_crs',None)=='WGS84' and getattr(spot,'latitude',None) is not None and getattr(spot,'longitude',None) is not None

def unavailable():
    return {'status':'unavailable','error_code':'coordinates_unverified','message':'历史坐标来源待核实，请重新选点或选择城市级天气参考','raw_json':{'error':'coordinates_unverified'}}

{#-
    Ánh xạ tọa độ (latitude, longitude) về ô lưới không gian (Spatial Grid) bước 0.5 độ (~55km).
    Khớp 1-1 với hàm snap_to_grid() trong script/crawl_data/crawl_social/crawl_weather_open_meteo.py.
-#}

{% macro weather_grid_id(lat_col, lon_col) %}
CASE
    WHEN {{ lat_col }} IS NOT NULL AND {{ lon_col }} IS NOT NULL
        THEN PRINTF('%.2f_%.2f', ROUND({{ lat_col }} * 2.0) / 2.0, ROUND({{ lon_col }} * 2.0) / 2.0)
END
{% endmacro %}

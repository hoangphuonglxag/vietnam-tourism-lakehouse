{% test equal_row_count(model, compare_model, compare_filter=none, compare_distinct_column=none, apply_tourism_video_filter=false) %}

{#-
    Kiểm tra số dòng trước và sau xử lý / join.
    - model                  : model sau xử lý (bảng Silver).
    - compare_model          : model trước xử lý (thường là staging hoặc bảng dimension).
    - compare_filter         : điều kiện lọc áp dụng lên compare_model (vd: chỉ bản ghi hợp lệ).
    - compare_distinct_column: nếu có, đếm DISTINCT biểu thức này thay vì COUNT(*)
                               (dùng khi model đã khử trùng lặp theo khóa).
    - apply_tourism_video_filter: nếu true, áp dụng thêm macro is_valid_tourism_youtube_video.
    Test thất bại (trả về 1 dòng) nếu hai con số khác nhau.
-#}
WITH model_count AS (
    SELECT COUNT(*) AS model_rows
    FROM {{ model }}
),

compare_count AS (
    SELECT
        {% if compare_distinct_column -%}
        COUNT(DISTINCT {{ compare_distinct_column }})
        {%- else -%}
        COUNT(*)
        {%- endif %} AS compare_rows
    FROM {{ compare_model }}
    {% if compare_filter or apply_tourism_video_filter -%}
    WHERE
        {% if compare_filter -%}
        ({{ compare_filter }})
        {%- endif %}
        {% if compare_filter and apply_tourism_video_filter -%}
        AND
        {%- endif %}
        {% if apply_tourism_video_filter -%}
        {{ is_valid_tourism_youtube_video('category', 'video_title', 'channel_name') }}
        {%- endif %}
    {%- endif %}
)

SELECT
    model_rows,
    compare_rows,
    model_rows - compare_rows AS row_difference
FROM model_count
CROSS JOIN compare_count
WHERE model_rows <> compare_rows

{% endtest %}

idf_component_register(
    SRCS "app.c"
         "wifi_sta.c"
         "link.c"
         "ui.c"
    INCLUDE_DIRS "."
    REQUIRES bsp esp_wifi esp_netif esp_event lwip nvs_flash
)

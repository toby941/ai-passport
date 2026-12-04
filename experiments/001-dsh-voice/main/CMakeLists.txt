idf_component_register(
    SRCS "app.c"
         "wifi_sta.c"
         "link.c"
         "ui.c"
    INCLUDE_DIRS "."
    REQUIRES bsp esp_timer esp_wifi esp_netif esp_event lwip nvs_flash
)

# app_config.h pulls in the gitignored secrets.h with __has_include, so the
# compiler's dependency file records nothing when the header is absent: creating
# it later would not rebuild these objects and the board would keep joining
# "CHANGE_ME". Declare the dependency explicitly once the file exists.
if(EXISTS "${CMAKE_CURRENT_LIST_DIR}/secrets.h")
    set_property(
        SOURCE "app.c" "wifi_sta.c" "link.c" "ui.c"
        APPEND PROPERTY OBJECT_DEPENDS "${CMAKE_CURRENT_LIST_DIR}/secrets.h"
    )
endif()

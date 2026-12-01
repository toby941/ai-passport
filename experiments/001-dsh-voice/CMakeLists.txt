cmake_minimum_required(VERSION 3.16)

# Standalone experiment project. It reuses the shared BSP and the repository
# sdkconfig defaults, then layers this experiment's own defaults on top (the
# later file wins), so nothing here touches the root main/ application.
set(EXTRA_COMPONENT_DIRS "${CMAKE_CURRENT_LIST_DIR}/../../components")
set(SDKCONFIG_DEFAULTS
    "${CMAKE_CURRENT_LIST_DIR}/../../sdkconfig.defaults;${CMAKE_CURRENT_LIST_DIR}/sdkconfig.defaults")

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

project(ai-passport-dsh-voice)

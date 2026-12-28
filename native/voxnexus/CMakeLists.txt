# One self-contained library (kotovox) so its llama/ggml copy cannot clash with llama-cpp-python's DLLs.
cmake_minimum_required(VERSION 3.24)
project(kotovox C CXX)

set(VOXNEXUS_SOURCE "" CACHE PATH "checkout of VoxNexusAI/voxnexus-mt.cpp")
option(KOTOVOX_VULKAN "also run on NVIDIA, AMD and Intel GPUs through Vulkan" OFF)
set(GGML_VULKAN ${KOTOVOX_VULKAN} CACHE BOOL "" FORCE)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
foreach(option LLAMA_BUILD_TESTS LLAMA_BUILD_EXAMPLES LLAMA_BUILD_SERVER LLAMA_BUILD_APP LLAMA_BUILD_UI
               LLAMA_CURL LLAMA_OPENSSL GGML_NATIVE GGML_OPENMP)
    set(${option} OFF CACHE BOOL "" FORCE)
endforeach()
set(LLAMA_BUILD_COMMON ON CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TOOLS OFF CACHE BOOL "" FORCE)

add_subdirectory(${VOXNEXUS_SOURCE} engine EXCLUDE_FROM_ALL)
add_subdirectory(${VOXNEXUS_SOURCE}/tools/voxnexus-mt voxnexus-mt EXCLUDE_FROM_ALL)
target_compile_definitions(voxnexus-mt PRIVATE VOXNEXUS_MT_BUILD VOXNEXUS_MT_SHARED)

add_library(kotovox SHARED empty.cpp)
if(KOTOVOX_VULKAN)
    set_target_properties(kotovox PROPERTIES OUTPUT_NAME kotovox-vulkan)
endif()
target_link_libraries(kotovox PRIVATE "$<LINK_LIBRARY:WHOLE_ARCHIVE,voxnexus-mt>" ggml)
if(UNIX AND NOT APPLE)
    target_link_options(kotovox PRIVATE "-Wl,--exclude-libs,libllama.a:libggml.a:libggml-base.a:libggml-cpu.a:libggml-vulkan.a")
endif()

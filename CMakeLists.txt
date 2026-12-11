# duel-engine (AGPL-3.0-or-later). Build:
#   cmake -B build -DOCGCORE_DIR=<ygopro-core checkout with lua/src submodule> -DDEPS_DIR=<dir with json.hpp, miniz/, sqlite/>
#   cmake --build build --config Release
# Targets:
#   mdd          static library: the whole engine (core, Lua, SQLite, miniz built in) behind include/mdd.h
#   duel-engine  the program: stdin / stdout over mdd (src/driver.cpp)
#   mdd_shared   mdd as a shared library (mdd.dll / libmdd.so / libmdd.dylib), for tests
# MDD_PROGRAM=OFF builds only mdd (iOS; another CMake project that add_subdirectory()s this one and links mdd).
cmake_minimum_required(VERSION 3.16)
project(duel_engine C CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

set(OCGCORE_DIR "" CACHE PATH "ygopro-core source (edo9300/ygopro-core)")
set(DEPS_DIR "" CACHE PATH "json.hpp, miniz/, sqlite/")
option(MDD_PROGRAM "build the duel-engine program and the shared library too" ON)
find_package(Threads REQUIRED)

# Lua 5.4 compiled as C++ with the engine's customization header in front, same as ygopro-core's own build. As C++,
# Lua raises errors as C++ exceptions: exceptions must stay on for everything here.
set(LUA_NAMES lapi lauxlib lbaselib lcode lctype ldebug ldo ldump lfunc lgc liolib llex lmathlib lmem lobject
    lopcodes lparser lstate lstring lstrlib ltable ltablib ltm lundump lvm lzio)
set(LUA_SRC)
foreach(n ${LUA_NAMES})
  set(w ${CMAKE_CURRENT_BINARY_DIR}/luawrap/${n}.cpp)
  file(WRITE ${w}.tmp "#include \"${OCGCORE_DIR}/lua/luaconf-customize.h\"\n#include \"${OCGCORE_DIR}/lua/src/${n}.c\"\n")
  configure_file(${w}.tmp ${w} COPYONLY)
  list(APPEND LUA_SRC ${w})
endforeach()
add_library(mdd_lua OBJECT ${LUA_SRC})
target_include_directories(mdd_lua PUBLIC ${OCGCORE_DIR}/lua/src)

set(OCG_NAMES card duel effect field interpreter libcard libdebug libduel libeffect libgroup ocgapi operations
    playerop processor processor_visit scriptlib)
set(OCG_SRC)
foreach(n ${OCG_NAMES})
  list(APPEND OCG_SRC ${OCGCORE_DIR}/${n}.cpp)
endforeach()
add_library(mdd_ocgcore OBJECT ${OCG_SRC})
target_include_directories(mdd_ocgcore PUBLIC ${OCGCORE_DIR})
target_link_libraries(mdd_ocgcore PUBLIC mdd_lua)
if(APPLE)   # as ygopro-core's own build does on macOS / iOS
  set_source_files_properties(${OCGCORE_DIR}/processor_visit.cpp PROPERTIES COMPILE_OPTIONS -fno-exceptions)
endif()

add_library(mdd_deps OBJECT ${DEPS_DIR}/sqlite/sqlite3.c ${DEPS_DIR}/miniz/miniz.c)
target_include_directories(mdd_deps PUBLIC ${DEPS_DIR} ${DEPS_DIR}/sqlite ${DEPS_DIR}/miniz)
target_compile_definitions(mdd_deps PUBLIC SQLITE_OMIT_LOAD_EXTENSION SQLITE_THREADSAFE=1)
if(APPLE)   # no network-filesystem lock styles: they need gethostuuid(), which iOS doesn't have
  target_compile_definitions(mdd_deps PRIVATE SQLITE_ENABLE_LOCKING_STYLE=0)
endif()

add_library(mdd_engine OBJECT src/engine.cpp src/messages.cpp)
target_include_directories(mdd_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_link_libraries(mdd_engine PUBLIC mdd_ocgcore mdd_deps)

set(MDD_PARTS mdd_lua mdd_ocgcore mdd_deps mdd_engine)
set(MDD_OBJECTS)
foreach(t ${MDD_PARTS})
  list(APPEND MDD_OBJECTS $<TARGET_OBJECTS:${t}>)
  set_property(TARGET ${t} PROPERTY POSITION_INDEPENDENT_CODE ON)   # mdd also goes into shared libraries
endforeach()
if(MSVC)
  target_compile_options(mdd_engine PRIVATE /bigobj /utf-8)
else()
  foreach(t mdd_lua mdd_ocgcore mdd_engine)
    target_compile_options(${t} PRIVATE -fexceptions)
  endforeach()
endif()

add_library(mdd STATIC ${MDD_OBJECTS})
target_include_directories(mdd PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_link_libraries(mdd PUBLIC Threads::Threads)
set(MDD_TARGETS ${MDD_PARTS} mdd)

if(MDD_PROGRAM)
  add_executable(duel-engine src/driver.cpp)
  target_link_libraries(duel-engine PRIVATE mdd)
  add_library(mdd_shared SHARED ${MDD_OBJECTS})
  target_link_libraries(mdd_shared PRIVATE Threads::Threads)
  set_target_properties(mdd_shared PROPERTIES OUTPUT_NAME mdd ARCHIVE_OUTPUT_NAME mdd_dll)   # mdd.lib is the static one
  if(WIN32)
    target_sources(mdd_shared PRIVATE src/mdd.def)
  endif()
  if(MINGW)
    target_link_options(duel-engine PRIVATE -static)
    target_link_options(mdd_shared PRIVATE -static)
  endif()
  list(APPEND MDD_TARGETS duel-engine mdd_shared)
endif()

if(MSVC)
  set_property(TARGET ${MDD_TARGETS} PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endif()

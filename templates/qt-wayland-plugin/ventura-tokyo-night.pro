QT += core gui waylandclient waylandclient-private
TEMPLATE = lib
CONFIG += plugin c++17 release
TARGET = ventura-tokyo-night

HEADERS += venturadecoration.h ventura_config.h
SOURCES += venturadecoration.cpp main.cpp
OTHER_FILES += metadata.json

QMAKE_CXXFLAGS += -Wall -Wextra -Wno-unused-parameter

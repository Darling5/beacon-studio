\getenv password APP_PASSWORD
CREATE USER beacon WITH PASSWORD :'password';
CREATE DATABASE studio OWNER beacon;

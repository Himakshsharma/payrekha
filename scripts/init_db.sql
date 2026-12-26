-- Two roles: the owner runs migrations, the app role only gets the grants it needs.
-- Local development passwords. Set real ones through your host's secret store.
CREATE ROLE payrekha_owner LOGIN PASSWORD 'payrekha_owner';
CREATE ROLE payrekha_app LOGIN PASSWORD 'payrekha_app';
CREATE DATABASE payrekha OWNER payrekha_owner;
CREATE DATABASE payrekha_test OWNER payrekha_owner;

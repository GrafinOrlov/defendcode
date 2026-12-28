<?php
// Local development only. No tokens or passwords in this file.

unset($CFG);
global $CFG;
$CFG = new stdClass();

$CFG->dbtype = 'pgsql';
$CFG->dblibrary = 'native';
$CFG->dbhost = 'db';
$CFG->dbname = 'moodle';
$CFG->dbuser = 'moodle';
$CFG->dbpass = getenv('MOODLE_DB_PASSWORD');
$CFG->prefix = 'mdl_';

$CFG->dboptions = [
    'dbpersist' => false,
    'dbport' => 5432,
];

$CFG->wwwroot = 'http://127.0.0.1:8100';
$CFG->dataroot = '/var/www/moodledata';
$CFG->admin = 'admin';
$CFG->directorypermissions = 02770;

$CFG->sessioncookie = 'DefendCodeMoodle';
$CFG->noemailever = true;
$CFG->site_is_public = false;
$CFG->disableupdateautodeploy = true;

$CFG->debug = 0;
$CFG->debugdisplay = 0;

require_once(__DIR__ . '/lib/setup.php');

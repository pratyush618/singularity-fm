@echo off

:: Script management utility for the definable.backend project
:: Usage: scripts [command] [options]
::
:: Commands:
::   create <name> -d "description"  : Create a new script
::   run <script_name> [command]     : Run an existing script by name
::   list                           : List all available scripts
::   help                           : Show this help message
::
:: Examples:
::   scripts create my_script -d "My script description"
::   scripts run ensure_model_props
::   scripts run ensure_model_props status
::   scripts run ensure_model_props rollback
::   scripts list

if "%1"=="" goto help
if "%1"=="help" goto help
if "%1"=="-h" goto help
if "%1"=="--help" goto help

if "%1"=="create" (
    :: Use create_script.py for script creation
    uv run python "src\scripts\core\create_script.py" %*
    goto end
)

if "%1"=="run" (
    :: Use script_runner.py for running scripts
    :: Remove 'run' from arguments and pass the rest
    shift
    uv run python "src\scripts\core\script_runner.py" %*
    goto end
)

if "%1"=="list" (
    :: Use script_runner.py to list scripts
    uv run python "src\scripts\core\script_runner.py" list
    goto end
)

:: Default: assume it's a script name to run
uv run python "src\scripts\core\script_runner.py" %*
goto end

:help
echo.
echo Script Management Utility for definable.backend
echo ==============================================
echo.
echo Usage: scripts [command] [options]
echo.
echo Commands:
echo   create ^<name^> -d "description"  : Create a new script
echo   run ^<script_name^> [command]     : Run an existing script by name
echo   list                           : List all available scripts
echo   help                           : Show this help message
echo.
echo Script Commands (for run):
echo   run      : Execute the script (default)
echo   status   : Check script execution status
echo   rollback : Rollback script changes
echo.
echo Examples:
echo   scripts create my_script -d "My script description"
echo   scripts run ensure_model_props
echo   scripts run ensure_model_props status
echo   scripts run ensure_model_props run --force
echo   scripts run ensure_model_props rollback
echo   scripts list
echo.
echo Quick Usage (script name as first argument):
echo   scripts ensure_model_props          : Run script
echo   scripts ensure_model_props status   : Check status
echo   scripts ensure_model_props rollback : Rollback
echo.

:end

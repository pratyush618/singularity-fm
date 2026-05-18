#!/usr/bin/env python3
"""
Base script interface for standardizing script development.
Provides a simple, generic architecture for script execution, tracking, and management.
"""

import ast
import asyncio
import hashlib
import inspect
import os
import platform
import re
import sys
import time
from abc import ABC, abstractmethod
from typing import Optional

import click
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Add the parent directory to the path so we can import from src
# This ensures all scripts can import from the src directory
parent_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if parent_dir not in sys.path:
  sys.path.insert(0, parent_dir)

from singularity.common.logger import log as logger
from singularity.db.engine import get_async_session


class BaseScript(ABC):
  """
  Base class for all scripts providing common functionality.

  Features provided:
  - Script execution tracking
  - Rollback capabilities
  - Status checking
  - Error handling and logging
  - CLI interface with Click
  - Force rerun support
  """

  def __init__(
    self,
    script_name: Optional[str] = None,
    auto_run: bool = False,
    rerun: bool = False,
    deprecated: bool = False,
    affected_tables: Optional[list[str]] = None,
    suppress_errors: bool = False,
  ):
    """
    Initialize the script with a unique name and auto-run configuration.

    Args:
        script_name: Unique identifier for the script. Defaults to the class name.
        auto_run: Whether this script should run automatically on app startup (default: False)
        rerun: Whether to force rerun even if already executed successfully (default: False)
        deprecated: Whether this script is deprecated (default: False)
        affected_tables: List of tables modified by this script (default: None)
    """
    self.script_name = script_name or self.__class__.__name__
    self.auto_run = auto_run
    self.rerun = rerun
    self.deprecated = deprecated
    self._affected_tables = affected_tables
    self.suppress_errors = suppress_errors

  @property
  def affected_tables(self) -> list[str]:
    """
    Get the list of tables affected by this script.
    If explicitly set, returns that list.
    Otherwise, intelligently infers dependencies by analyzing the source code.
    """
    if self._affected_tables is not None:
      return self._affected_tables

    return self._infer_affected_tables()

  def _infer_affected_tables(self) -> list[str]:
    """
    Analyze script source code to infer table dependencies using AST and Regex.
    Looks for SQL patterns in string literals.
    """
    tables = set()
    try:
      # Get source code of the concrete class
      # We need to handle potential indentation execution issues if class is defined in a function (unlikely for scripts)
      source = inspect.getsource(self.__class__)
      tree = ast.parse(source)

      # Regex to find table names in SQL statements
      # Matches: FROM table, JOIN table, UPDATE table, INTO table
      # Handles potentially quoted names like "table"
      # We use a broad pattern to catch SQL-like strings
      sql_pattern = re.compile(r'\b(?:FROM|JOIN|UPDATE|INTO|TABLE)\s+(?:ONLY\s+)?([a-zA-Z0-9_]+|"[a-zA-Z0-9_]+")', re.IGNORECASE)

      for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
          # Check string literals for SQL patterns
          val = node.value.strip()
          # Simple heuristic: if it looks like SQL
          if "SELECT" in val.upper() or "INSERT" in val.upper() or "UPDATE" in val.upper() or "DELETE" in val.upper():
            matches = sql_pattern.findall(val)
            for match in matches:
              # Clean up quotes if present
              table_name = match.strip('"')
              # Filter out common SQL keywords that might be matched by mistake
              if table_name.upper() not in ("SELECT", "WHERE", "SET", "VALUES", "AND", "OR", "NOT", "NULL", "TRUE", "FALSE"):
                tables.add(table_name)

    except Exception as e:
      logger.warning(f"Failed to infer dependencies for {self.script_name}: {e}")

    if tables:
      logger.debug(f"Inferred dependencies for {self.script_name}: {tables}")

    return list(tables)

  def log_error(self, msg: str) -> None:
    """
    Log an error message, respecting the suppress_errors flag.
    If suppress_errors is True, logs as WARNING.
    Otherwise, logs as ERROR.
    """
    if self.suppress_errors:
      logger.warning(msg)
    else:
      logger.error(msg)

  @abstractmethod
  async def execute(self, db: AsyncSession) -> None:
    """
    Main script execution logic.
    Implement your script's core functionality here.

    Args:
        db: Database session for performing operations
    """
    pass

  async def rollback(self, db: AsyncSession) -> None:
    """
    Rollback logic for the script.
    Override this method to provide rollback functionality.

    Args:
        db: Database session for performing operations
    """
    logger.warning(f"No rollback implementation provided for script '{self.script_name}'")

  async def verify(self, db: AsyncSession) -> bool:
    """
    Verify script execution was successful.
    Override this method to provide custom verification logic.

    Args:
        db: Database session for performing operations

    Returns:
        True if verification passes, False otherwise
    """
    return True

  def calculate_script_hash(self) -> str:
    """
    Calculate SHA-256 hash of the script's source file content.
    This is used to detect if the script has been modified since last execution.

    Returns:
        Hex digest of the file content hash
    """
    try:
      # Get the file path of the script class
      script_file = inspect.getfile(self.__class__)

      # Read the file content
      with open(script_file, "rb") as f:
        content = f.read()

      # Calculate SHA-256 hash
      return hashlib.sha256(content).hexdigest()

    except Exception as e:
      logger.error(f"Failed to calculate script hash for '{self.script_name}': {e}")
      # Return empty string if hash calculation fails
      return ""

  async def check_script_modified(self, db: AsyncSession) -> bool:
    """
    Check if the script has been modified since last successful execution.
    Compares current file hash with stored hash in database.

    Args:
        db: Database session for performing operations

    Returns:
        True if script has been modified (or no hash stored), False if unchanged
    """
    current_hash = self.calculate_script_hash()

    if not current_hash:
      # If we can't calculate hash, assume modified to be safe
      return True

    try:
      # Fetch stored hash from database
      result = await db.execute(
        text("SELECT content_hash FROM script_run_tracker WHERE script_name = :script_name ORDER BY updated_at DESC LIMIT 1"),
        {"script_name": self.script_name},
      )
      row = result.fetchone()

      if not row or not row[0]:
        # No hash stored yet, consider as modified
        return True

      stored_hash = row[0]

      # Compare hashes
      is_modified = current_hash != stored_hash

      if is_modified:
        logger.info(f"Script '{self.script_name}' detected as modified (hash changed)")

      return is_modified

    except Exception as e:
      logger.error(f"Failed to check script modification status: {e}")
      # On error, assume modified to trigger re-execution
      return True

  async def check_script_executed(self, db: AsyncSession) -> bool:
    """Check if this script has already been executed successfully."""
    result = await db.execute(
      text("SELECT status FROM script_run_tracker WHERE script_name = :script_name ORDER BY updated_at DESC LIMIT 1"),
      {"script_name": self.script_name},
    )
    row = result.fetchone()
    return row[0] == "success" if row else False

  async def log_script_execution(self, db: AsyncSession, status: str, error_message: Optional[str] = None, content_hash: Optional[str] = None):
    """Log the script execution with status and optional content hash."""
    try:
      # Calculate hash if not provided
      if content_hash is None:
        content_hash = self.calculate_script_hash()

      # Check if entry exists
      result = await db.execute(text("SELECT 1 FROM script_run_tracker WHERE script_name = :script_name"), {"script_name": self.script_name})
      exists = result.scalar()

      if exists:
        # Update existing record
        await db.execute(
          text("""
                        UPDATE script_run_tracker
                        SET status = :status,
                            error_message = :error_message,
                            content_hash = :content_hash,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE script_name = :script_name
                    """),
          {"script_name": self.script_name, "status": status, "error_message": error_message, "content_hash": content_hash},
        )
      else:
        # Insert new record
        await db.execute(
          text("""
                        INSERT INTO script_run_tracker (script_name, status, error_message, content_hash)
                        VALUES (:script_name, :status, :error_message, :content_hash)
                    """),
          {"script_name": self.script_name, "status": status, "error_message": error_message, "content_hash": content_hash},
        )
      await db.commit()
      logger.info(f"Logged execution of script '{self.script_name}' with status: {status}")
    except Exception as e:
      await db.rollback()
      logger.error(f"Failed to log script execution: {str(e)}")
      raise

  async def run_script(self, force_rerun: bool = False):
    """Main function to execute the script with tracking and error handling."""
    logger.info(f"Starting {self.script_name} script...")

    async with get_async_session()() as db:
      try:
        # Check if script has already been executed successfully
        already_executed = await self.check_script_executed(db)

        # Check if script has been modified since last run
        script_modified = await self.check_script_modified(db)

        if script_modified and not force_rerun:
          if self.deprecated:
            logger.warning(f"Script '{self.script_name}' has been modified but is deprecated. Skipping auto-rerun.")
          else:
            logger.info(f"Script '{self.script_name}' has been modified, forcing re-execution...")
            force_rerun = True

        if not force_rerun and already_executed:
          logger.info(f"Script '{self.script_name}' has already been executed successfully. Use --force to rerun.")
          return

        # Log script execution as pending
        await self.log_script_execution(db, "pending")

        # Execute the main script logic
        await self.execute(db)

        # Verify execution was successful
        verification_passed = await self.verify(db)

        if verification_passed:
          # Log successful script execution
          await self.log_script_execution(db, "success")
          logger.info(f"Script '{self.script_name}' completed successfully.")
        else:
          raise Exception("Script verification failed")

      except Exception as e:
        error_message = str(e)

        if self.suppress_errors:
          logger.warning(f"Error executing script (suppressed): {error_message}")
          await self.log_script_execution(db, "failed", f"Suppressed error: {error_message}")
        else:
          logger.error(f"Error executing script: {error_message}")
          # Log failed execution
          await self.log_script_execution(db, "failed", error_message)
          raise

  async def rollback_script(self):
    """Rollback the script execution."""
    logger.info(f"Starting rollback for {self.script_name} script...")

    async with get_async_session()() as db:
      try:
        # Check if script was executed successfully
        if not await self.check_script_executed(db):
          logger.warning(f"Script '{self.script_name}' was not executed successfully. Nothing to rollback.")
          return

        # Execute rollback logic
        await self.rollback(db)

        # Log rollback execution
        await self.log_script_execution(db, "rolled_back")
        logger.info(f"Script '{self.script_name}' rolled back successfully.")

      except Exception as e:
        error_message = str(e)
        logger.error(f"Error during rollback: {error_message}")

        # Log failed rollback
        await self.log_script_execution(db, "failed", f"Rollback failed: {error_message}")
        raise

  async def check_status(self):
    """Check the execution status of the script."""
    async with get_async_session()() as db:
      try:
        result = await db.execute(
          text("""
                        SELECT status, error_message, updated_at
                        FROM script_run_tracker
                        WHERE script_name = :script_name
                        ORDER BY updated_at DESC
                        LIMIT 1
                    """),
          {"script_name": self.script_name},
        )
        row = result.fetchone()

        if not row:
          click.echo(f"Script '{self.script_name}' has never been executed.")
          return

        status, error_msg, updated_at = row
        click.echo(f"Script: {self.script_name}")
        click.echo(f"Status: {status}")
        click.echo(f"Last Updated: {updated_at}")

        if error_msg and status == "failed":
          click.echo(f"Error: {error_msg}")

      except Exception as e:
        click.echo(f"Error checking status: {e}")

  def create_cli(self):
    """Create Click CLI interface for the script."""

    @click.group()
    def cli():
      f"""{self.script_name} script with management capabilities."""
      pass

    @cli.command()
    @click.option("--force", is_flag=True, help="Force rerun even if script was already executed successfully")
    def run(force):
      """Run the script."""
      try:
        asyncio.run(self.run_script(force_rerun=force))

        # Give connections time to close properly on Windows
        if platform.system() == "Windows":
          time.sleep(1)

      except KeyboardInterrupt:
        logger.info("Script interrupted by user")
      except Exception as e:
        logger.error(f"Script failed: {e}")
        sys.exit(1)

    @cli.command()
    def rollback():
      """Rollback the script to previous state."""
      try:
        asyncio.run(self.rollback_script())

        # Give connections time to close properly on Windows
        if platform.system() == "Windows":
          time.sleep(1)

      except KeyboardInterrupt:
        logger.info("Rollback interrupted by user")
      except Exception as e:
        logger.error(f"Rollback failed: {e}")
        sys.exit(1)

    @cli.command()
    def status():
      """Check the execution status of the script."""
      try:
        asyncio.run(self.check_status())
      except Exception as e:
        click.echo(f"Failed to check status: {e}")
        sys.exit(1)

    return cli

  def main(self):
    """Entry point for backward compatibility - runs the script directly."""
    asyncio.run(self.run_script())

  def run_cli(self):
    """
    Run the CLI interface.
    Call this in your script's __main__ block.
    """
    if len(sys.argv) == 1:
      # No arguments, run the script directly for backward compatibility
      try:
        self.main()

        # Give connections time to close properly on Windows
        if platform.system() == "Windows":
          time.sleep(1)

      except KeyboardInterrupt:
        logger.info("Script interrupted by user")
      except Exception as e:
        logger.error(f"Script failed: {e}")
    elif len(sys.argv) == 2 and sys.argv[1] == "--force":
      # Handle --force as a top-level option for backward compatibility
      try:
        asyncio.run(self.run_script(force_rerun=True))

        # Give connections time to close properly on Windows
        if platform.system() == "Windows":
          time.sleep(1)

      except KeyboardInterrupt:
        logger.info("Script interrupted by user")
      except Exception as e:
        logger.error(f"Script failed: {e}")
    else:
      # Arguments provided, use click CLI
      cli = self.create_cli()
      cli()

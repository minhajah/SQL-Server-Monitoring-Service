/* PY-005 Increment 4: read-only adjacent source identity evidence.
   Run in master, same connection as collector, in approved nonproduction tests.
   Metadata visibility can be incomplete. This does not prove counter continuity.
   Result 1: instance identity; result 2: file identity (COL-05 only).
   No permanent objects or changes to the collector output schema. */
USE master;
SET NOCOUNT ON;
DECLARE @CaptureUTC datetime2(7) = SYSUTCDATETIME();
SELECT CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')) AS ServerName,
       @CaptureUTC AS CapturedUTC, sqlserver_start_time AS StartupLocal,
       sqlserver_start_time_ms_ticks AS StartupTicks
FROM sys.dm_os_sys_info;
SELECT CONCAT(F.database_id, ':', F.file_id) AS ResourceKey,
       R.database_guid AS DatabaseGuid, F.file_guid AS FileGuid,
       R.recovery_fork_guid AS RecoveryForkGuid
FROM sys.dm_io_virtual_file_stats(NULL,NULL) AS I
JOIN sys.master_files AS F ON F.database_id=I.database_id AND F.file_id=I.file_id
JOIN sys.databases AS D ON D.database_id=F.database_id
LEFT JOIN sys.database_recovery_status AS R ON R.database_id=F.database_id
ORDER BY F.database_id,F.file_id;

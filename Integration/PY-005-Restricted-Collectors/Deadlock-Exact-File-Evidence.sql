/* COL-11 diagnostic sidecar. SQL Server 2016–2022; no permanent objects.
   Run only on approved UAT. Exact current system_health file; no wildcard.
   Full file observation, not a bounded physical I/O guarantee. Client timeout required.
   Consume ALL result sets successfully; reject >10000 rows or source change.
*/
USE master;
SET NOCOUNT ON;
SET LOCK_TIMEOUT 5000;
SET DEADLOCK_PRIORITY LOW;
DECLARE @file nvarchar(260), @after nvarchar(260), @startup datetime2(3), @afterStartup datetime2(3);
SELECT @startup=sqlserver_start_time FROM sys.dm_os_sys_info;
SELECT @file=TRY_CAST(t.target_data AS xml).value('(/EventFileTarget/File/@name)[1]','nvarchar(260)')
FROM sys.dm_xe_sessions s JOIN sys.dm_xe_session_targets t ON s.address=t.event_session_address
WHERE s.name=N'system_health' AND t.target_name=N'event_file';
IF @file IS NULL OR RIGHT(@file,4)<>N'.xel' OR CHARINDEX(N'*',@file)>0 OR CHARINDEX(N'?',@file)>0
    THROW 51000,'Exact system_health file unavailable.',1;
SELECT CONVERT(nvarchar(128),SERVERPROPERTY('ServerName')) AS ServerName,
       @file AS FileName, CONVERT(varchar(33),@startup,126) AS StartupLocal;
SELECT TOP (10001) file_name AS FileName, file_offset AS FileOffset,
       object_name AS EventName,
       CONVERT(varchar(64),HASHBYTES('SHA2_256',CONVERT(nvarchar(max),event_data)),2) AS EventDigest
FROM sys.fn_xe_file_target_read_file(@file,NULL,NULL,NULL);
SELECT @afterStartup=sqlserver_start_time FROM sys.dm_os_sys_info;
SELECT @after=TRY_CAST(t.target_data AS xml).value('(/EventFileTarget/File/@name)[1]','nvarchar(260)')
FROM sys.dm_xe_sessions s JOIN sys.dm_xe_session_targets t ON s.address=t.event_session_address
WHERE s.name=N'system_health' AND t.target_name=N'event_file';
SELECT CASE WHEN @after=@file AND @afterStartup=@startup THEN 1 ELSE 0 END AS SourceUnchanged;

/* COL-16 UAT diagnostic only. Set retained anchor from an approved prior
   observation. No bootstrap from zero, no job messages, no writes to msdb.
   Client must enforce command timeout and consume all result sets. */
USE msdb;
SET NOCOUNT ON;
SET LOCK_TIMEOUT 5000;
SET DEADLOCK_PRIORITY LOW;
DECLARE @Anchor int = NULL; -- REQUIRED: prior retained instance_id
IF @Anchor IS NULL OR @Anchor <= 0 THROW 50001, 'Retained anchor required.', 1;
DECLARE @Highest int = (SELECT MAX(instance_id) FROM dbo.sysjobhistory);
IF @Highest IS NULL OR @Highest < @Anchor THROW 50002, 'History reset or purge suspected.', 1;
DECLARE @Page TABLE (Position int PRIMARY KEY, Fingerprint varchar(64), RunStatus int);
INSERT @Page
SELECT TOP (502) instance_id,
 LOWER(CONVERT(varchar(64), HASHBYTES('SHA2_256', CONCAT(instance_id,':',job_id,':',step_id,':',run_status,':',run_date,':',run_time,':',run_duration)),2)), run_status
FROM dbo.sysjobhistory
WHERE instance_id >= @Anchor AND instance_id <= @Highest
ORDER BY instance_id;
IF NOT EXISTS (SELECT 1 FROM @Page WHERE Position=@Anchor) THROW 50003, 'Retained anchor missing.', 1;
SELECT CONVERT(nvarchar(128),SERVERPROPERTY('ServerName')) AS ServerName, @Highest AS HighestBefore;
SELECT Position,Fingerprint,RunStatus FROM @Page ORDER BY Position;
SELECT MAX(instance_id) AS HighestAfter FROM dbo.sysjobhistory;
/* First row is the anchor; subsequent rows include all steps and job outcomes.
   Equal high-water marks do not prove no concurrent purge/reseed. */

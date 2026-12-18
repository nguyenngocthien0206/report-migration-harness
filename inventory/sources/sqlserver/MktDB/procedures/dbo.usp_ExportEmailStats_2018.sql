-- Synthetic legacy export procedure (demo). E-mail visits per month, written for the 2018 newsletter.
CREATE PROCEDURE dbo.usp_ExportEmailStats_2018
AS
SET NOCOUNT ON

SELECT CONVERT(char(7), t.TouchedAt, 120) AS VisitMonth,
       c.CampaignCode,
       COUNT(*) AS Visits,
       COUNT(DISTINCT t.VisitorID) AS Visitors
FROM dbo.Touchpoint t (NOLOCK)
     LEFT OUTER JOIN dbo.Campaign c (NOLOCK) ON c.CampaignID = t.CampaignID
WHERE t.ChannelCode = 'EMAIL'
GROUP BY CONVERT(char(7), t.TouchedAt, 120), c.CampaignCode
ORDER BY VisitMonth, c.CampaignCode

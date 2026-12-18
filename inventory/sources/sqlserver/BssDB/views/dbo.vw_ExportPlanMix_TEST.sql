-- Synthetic legacy export view (demo). TEST - prepaid/postpaid mix by activation month.
-- TODO: check the numbers with the product team before anyone uses this
CREATE VIEW dbo.vw_ExportPlanMix_TEST
AS
SELECT
    CONVERT(char(7), ActivationDate, 120)                           AS ActivationMonth,
    SUM(CASE WHEN SubscriptionType = 'PREPAID' THEN 1 ELSE 0 END)   AS PrepaidCount,
    SUM(CASE WHEN SubscriptionType = 'POSTPAID' THEN 1 ELSE 0 END)  AS PostpaidCount
FROM dbo.Subscriber
GROUP BY CONVERT(char(7), ActivationDate, 120);

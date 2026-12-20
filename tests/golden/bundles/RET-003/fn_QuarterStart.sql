-- Synthetic legacy helper function (demo). First day of a quarter written as 2026Q2.
CREATE FUNCTION dbo.fn_QuarterStart (@Quarter char(6))
RETURNS date
AS
BEGIN
    DECLARE @Year int, @QuarterNo int;

    SET @Year = CAST(SUBSTRING(@Quarter, 1, 4) AS int);
    SET @QuarterNo = CAST(SUBSTRING(@Quarter, 6, 1) AS int);

    RETURN DATEFROMPARTS(@Year, (@QuarterNo - 1) * 3 + 1, 1);
END;

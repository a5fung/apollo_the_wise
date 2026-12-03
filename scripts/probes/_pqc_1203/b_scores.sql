SET default_transaction_read_only = on;
SELECT score_date, ticker, rs_rank, round(rs_composite::numeric,1) rs, round(raw_1m::numeric,3) r1m, round(raw_3m::numeric,3) r3m, close, round(adv_20::numeric,0) adv20, sector
FROM mi_stock_scores WHERE score_date >= '2026-11-20'
 AND ticker IN ('LAES','ARQQ','BTQ','QUBT','IONQ','RGTI','QBTS','WKEY','QMCO','SEALSQ','PQC','QNC','QNCCF','ONE','BTQQF','ARQQW','NET','CRWD','FTNT','PANW','ZS','OKTA','S','NTSK','QLYS','TENB','RPD','CYBR','CHKP','FFIV','SAIL','VRNS','AKAM','LAES','INFQ','XNDA','HON','QS')
ORDER BY ticker, score_date;

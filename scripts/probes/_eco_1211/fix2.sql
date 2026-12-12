BEGIN;
UPDATE mi_theme_ecosystems SET e_code='E-INDL', method='manual_eco_1211', assigned_at=now()
 WHERE theme_name IN ('Security & Public Safety Systems (Home Security, Cameras, Body Armor)',
                      'Cement, Aggregates & Heavy Construction Materials')
   AND method='keyword';
SELECT theme_name, e_code, method FROM mi_theme_ecosystems WHERE method='manual_eco_1211' ORDER BY 1;
COMMIT;

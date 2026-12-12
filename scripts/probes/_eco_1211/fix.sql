BEGIN;
UPDATE mi_theme_ecosystems SET e_code='E-CONS', method='manual_eco_1211', assigned_at=now()
 WHERE theme_name IN ('Auto Aftermarket, Powertrain & Preventive Maintenance Services',
                      'Las Vegas & Macau Destination Resort and Live Entertainment Venues',
                      'Agricultural Commodity Processing & Animal Protein/Rendering')
   AND method='keyword';
SELECT theme_name, e_code, method FROM mi_theme_ecosystems WHERE method='manual_eco_1211';
COMMIT;

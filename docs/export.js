const exportLabels = {
  EN:['Download data','Time filters use stranding dates.','All matching cells, including those outside the view.','Apply filters first.','Cells','Mean estimated deaths','Cancel','Download ZIP','Download failed'],
  'PT-BR':['Baixar dados','Filtros temporais usam a data do encalhe.','Todas as células filtradas, inclusive fora da tela.','Aplique os filtros primeiro.','Células','Estimativa média de mortes','Cancelar','Baixar ZIP','Falha ao baixar'],
  ES:['Descargar datos','Los filtros usan la fecha de varamiento.','Todas las celdas filtradas, incluso fuera de la vista.','Primero aplique los filtros.','Celdas','Estimación media de muertes','Cancelar','Descargar ZIP','Error de descarga'],
  FR:['Télécharger les données','Les dates sont celles des échouages.','Toutes les cellules filtrées, même hors écran.','Appliquez les filtres avant de télécharger.','Cellules','Estimation moyenne des décès','Annuler','Télécharger ZIP','Échec du téléchargement']
};
let labels, preview;
function setExportLanguage(lang){
  labels=exportLabels[lang] || exportLabels.EN;
  $('exportBtn').textContent=$('exportTitle').textContent=labels[0];
  $('dateBasis').textContent=labels[1];
  $('exportScope').textContent=labels[2]+' '+labels[1];
  $('exportClose').textContent=labels[6];
  $('exportSave').textContent=labels[7];
}

const metrics = {
  weight_csp:'weighted_positions', mortality_est_csp_low:'mortality_lower',
  mortality_est_csp_mean:'mortality_mean', mortality_est_csp_high:'mortality_upper'
};
const shortNames = {
  weighted_positions:'weighted',mortality_lower:'mort_low',mortality_mean:'mort_mean',
  mortality_upper:'mort_high',mortality_km2:'mean_km2',display_value:'display',legend_class:'class_id'
};

function collectExport({data,sel,ct,res,breaks}){
  const predicate=makePredicate(sel), features=[];
  let total=0;
  // Use the source collection, never Leaflet's viewport-limited layer.
  for(const {geometry,properties:{h3_index,groups}} of data.collection.features){
    const sums={weighted_positions:0,mortality_lower:0,mortality_mean:0,mortality_upper:0};
    let matched=false;
    for(const group of groups){
      if(!predicate(group)) continue;
      matched=true;
      for(const [key,name] of Object.entries(metrics)){
        if(!Number.isFinite(group[key])) throw Error('Invalid metric: '+key);
        sums[name]+=group[key];
      }
    }
    if(!matched) continue;
    const [latitude,longitude]=SpatialIO.cellToLatLng(h3_index);
    const area_km2=SpatialIO.cellArea(h3_index,'km2');
    const display_value=sums[metrics[ct]];
    total+=sums.mortality_mean;
    features.push({type:'Feature',geometry,properties:{
      h3_index,resolution:Number(res.slice(1)),latitude,longitude,area_km2,...sums,
      mortality_km2:sums.mortality_mean/area_km2,display_value,
      legend_class:breaks ? 1+Math.max(0,Math.min(breaks.length-2,computeBinIndex(display_value,breaks))) : 0
    }});
  }
  const filters=Object.fromEntries(Object.entries(sel).map(([key,set])=>[key,[...set]]));
  return {features,total,metadata:{resolution:res,filters,display_metric:metrics[ct],
    temporal_basis:'stranding date',scope:'All matching H3 cells',crs:'EPSG:4326',
    viewport_legend_breaks:breaks,cell_count:features.length,mean_deaths:total}};
}

function addShape(files,features){
  const rows=features.map(f=>Object.fromEntries(Object.entries(f.properties)
    .map(([name,value])=>[shortNames[name]||name,value])));
  const polygons=features.map(({geometry})=>{
    if(geometry.type!=='Polygon'||geometry.coordinates.length!==1) throw Error('Expected H3 polygon');
    const ring=geometry.coordinates[0];
    // Shapefile exterior rings run clockwise, unlike GeoJSON.
    const area=ring.slice(1).reduce((s,[x,y],i)=>s+ring[i][0]*y-ring[i][1]*x,0);
    return [area>0 ? ring.slice().reverse() : ring];
  });
  SpatialIO.write(rows,'POLYGON',polygons,(error,parts)=>{
    if(error) throw error;
    for(const key of ['shp','shx','dbf']) files['mortality.'+key]=new Uint8Array(parts[key].buffer);
    files['mortality.prj']=SpatialIO.strToU8(parts.prj);
  });
}

async function exportZip({features,metadata},format){
  const response=await fetch('./data-manifest.json');
  if(!response.ok) throw Error('Missing source manifest');
  const {source_sha256,built_utc,metrics:definitions}=await response.json();
  const encode=SpatialIO.strToU8;
  const files={
    'metadata.json':encode(JSON.stringify({...metadata,format,source_sha256,built_utc,
      exported_utc:new Date().toISOString(),definitions,metrics,shapefile_aliases:shortNames},null,2)),
    'README.txt':encode('Pontoporia blainvillei | WGS84 | One row per matching H3 cell, including off-screen cells.\n'+
      'Year, month and season refer to stranding, not estimated death. Empty filter lists mean unrestricted.\n'+
      'Sum weighted_positions, not rows. Lower, mean and upper deaths use 39%, 31% and 24% flotation.\n'+
      'Coordinates are H3 centers. mortality_km2 = mean deaths / full cell area (km2), including land.\n'+
      'display_value is the selected metric. legend_class uses viewport breaks (1-based, clamped; 0 if unavailable).\n'+
      'See metadata.json for filters, definitions and DBF aliases. Prefer GeoJSON or CSV for numeric precision.'),
    'citation.txt':encode('Fonseca et al. | Franciscana mortality\nhttps://github.com/GabrielFragaF/Fonseca_Franciscana_Mortality\n')
  };
  if(format==='shp') addShape(files,features);
  else if(format==='csv'){
    const keys=Object.keys(features[0].properties);
    files['mortality.csv']=encode([keys.join(','),...features.map(f=>keys.map(k=>f.properties[k]).join(','))].join('\r\n'));
  }else files['mortality.geojson']=encode(JSON.stringify({type:'FeatureCollection',features}));
  return SpatialIO.zipSync(files);
}

$('exportBtn').onclick=()=>{
  if(dirty) return bumpToast(labels[3]);
  try{
    preview=collectExport(exportState);
    $('exportStats').textContent='H3 '+preview.metadata.resolution+' | '+labels[4]+': '+preview.features.length+
      ' | '+labels[5]+': '+preview.total.toFixed(2);
    $('exportSave').disabled=!preview.features.length;
    $('exportDialog').showModal();
  }catch(error){ console.error(error); bumpToast(labels[8]); }
};
$('exportSave').onclick=async()=>{
  const snapshot=preview, format=$('exportFormat').value;
  $('exportSave').disabled=true;
  try{
    const bytes=await exportZip(snapshot,format);
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([bytes],{type:'application/zip'}));
    link.download='Franciscana_Mortality_H3_'+snapshot.metadata.resolution+'_'+format+'.zip';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    $('exportDialog').close();
  }catch(error){ console.error(error); $('exportStats').textContent=labels[8]; }
  finally{ $('exportSave').disabled=false; }
};

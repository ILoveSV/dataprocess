import com.comsol.model.GeomFeature;
import com.comsol.model.GeomSequence;
import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
import java.util.ArrayList;
import java.util.Arrays;

public class BuildDischargeReceivers {
  private static final String ROOT="C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/simulation/projects/tower_4t_geometry/";
  private static final String OUT=ROOT+"receiver_models/";

  private static GeomFeature shape(GeomSequence g,String id,String type,String label) {
    g.create(id,type);
    GeomFeature f=g.feature(id);
    f.label(label);
    return f;
  }

  private static GeomFeature cylinder(GeomSequence g,String id,String r,String h,String z) {
    var f=shape(g,id,"Cylinder",id);
    f.set("r",r); f.set("h",h); f.set("pos",new String[]{"0","0",z});
    return f;
  }

  private static void block(GeomSequence g,String id,String[] size,String[] pos) {
    var f=shape(g,id,"Block",id);
    f.set("size",size); f.set("pos",pos);
  }

  private static void select(GeomFeature f) {
    f.set("selresult",true); f.set("selresultshow","all");
  }

  private static void diff(GeomSequence g,String id,String label,String base,boolean keep,String... tools) {
    var f=shape(g,id,"Difference",label);
    f.selection("input").set(base);
    f.selection("input2").set(tools);
    f.set("keepsubtract",keep); select(f);
  }

  private static void freshWater(GeomSequence g,boolean square) {
    cylinder(g,"fillBody","tower_r-wall","body_h-wall","wall");
    var roof=shape(g,"fillShoulder","Cone","Water up to the top neck");
    roof.set("specifytop","radius"); roof.set("r","tower_r-wall"); roof.set("rtop","cap_r-wall");
    roof.set("h","shoulder_h"); roof.set("pos",new String[]{"0","0","body_h"});
    cylinder(g,"fillNeck","cap_r-wall","cap_h-wall","body_h+shoulder_h");
    var fill=shape(g,"fillEnvelope","Union","Fill to the inside of the lid (no headspace)");
    fill.selection("input").set(new String[]{"fillBody","fillShoulder","fillNeck"});
    fill.set("intbnd",false);
    if(square) {
      block(g,"boxWaterExclusion",new String[]{"box_side","box_side","box_side"},
          new String[]{"-box_side/2","-box_side/2","mount_z-box_side/2"});
      diff(g,"freshWater","Freshwater excluding the sealed cube","fillEnvelope",false,"boxWaterExclusion");
    } else {
      cylinder(g,"baseWaterExclusion","can_base_r","can_base_h","can_bottom");
      cylinder(g,"upperWaterExclusion","can_upper_r","can_upper_h","can_bottom+can_base_h");
      // The band is an actual shell feature; remove only its volume, not its open annulus.
      diff(g,"fillMinusDevice","Water outside sealed cylindrical envelopes","fillEnvelope",false,
          "baseWaterExclusion","upperWaterExclusion");
      diff(g,"freshWater","Freshwater excluding the sealed casings and joint band","fillMinusDevice",true,"collarRing");
    }
  }

  private static void build(String input,String output,boolean tower,boolean square) throws Exception {
    Model m=ModelUtil.load("Receiver",ROOT+input);
    m.modelPath(OUT); m.label(output);
    m.title("Discharge case - air and 1 mm virtual receiving sphere (geometry)");
    m.description("Geometry only. Observed supply settings are metadata, not electrical boundary conditions.");
    m.param().set("a_rx","1[mm]","Virtual receiving sphere radius");
    m.param().set("air_halfwidth","6[m]","Provisional lateral air-domain truncation");
    m.param().set("air_top","5[m]","Provisional air-domain height");
    if(tower) m.param().set("sigma_water_nominal","0.05[S/m]","Provisional freshwater conductivity; not measured");
    if(square) m.param().set("V_needle_reported","10[kV]","Reported nominal needle-plate working condition, not imposed");
    else {
      m.param().set("V_excitation_ref","1[V]","Placeholder unit excitation scale, not battery or boost output");
      if(!tower) {
        m.param().set("rx_distance","1.6[m]","From device front; set to 4 m for the second position");
        m.param().set("rx_distance_far","4[m]","Second tabletop receiver position for a separate solve");
        m.param().set("V_battery_low","8[V]","Reported input setting only");
        m.param().set("V_battery_high","16[V]","Reported input setting only");
      }
    }
    var c=m.component("comp1");
    var g=c.geom("geom1");
    // Replace the marker with the actual sphere; the receiver distance remains parametric.
    g.feature().remove("rx");
    if(tower) freshWater(g,square);
    var sphere=shape(g,"receiverSphere","Sphere","Virtual receiving sphere a = 1 mm");
    sphere.set("r","a_rx");
    sphere.set("pos",new String[]{"0","rx_y","rx_height"});
    select(sphere);
    block(g,"airEnvelope",new String[]{"2*air_halfwidth","2*air_halfwidth","air_top"},
        new String[]{"-air_halfwidth","-air_halfwidth","0"});
    var exclude=new ArrayList<String>(Arrays.asList("receiverSphere"));
    if(tower) exclude.addAll(Arrays.asList("towerShell","freshWater"));
    else exclude.addAll(Arrays.asList("tableTop","leg1","leg2","leg3","leg4"));
    if(square) exclude.addAll(Arrays.asList("cubeShell","needle","plate"));
    else exclude.addAll(Arrays.asList("lowerShell","upperShell","collarRing"));
    diff(g,"air","Air outside solid and water domains; includes sealed cavities","airEnvelope",true,exclude.toArray(new String[0]));
    g.run();
    for(String tag:exclude) {
      int n=c.selection("geom1_"+tag+"_dom").entities(3).length;
      if(n!=1) throw new IllegalStateException(tag+" has "+n+" domains in "+output);
    }
    int air=c.selection("geom1_air_dom").entities(3).length;
    if(air!=(square?2:3)||c.physics().tags().length!=0||m.study().tags().length!=0)
      throw new IllegalStateException("Incorrect air topology or non-geometry setup: "+air);
    if(!tower) {
      m.param().set("rx_distance","rx_distance_far");
      g.run();
      if(c.selection("geom1_receiverSphere_dom").entities(3).length!=1 ||
          Math.abs(-m.param().evaluate("rx_y")-m.param().evaluate("device_front")-4)>1e-10)
        throw new IllegalStateException("4 m geometry failed");
      m.param().set("rx_distance","1.6[m]");
      g.run();
    }
    m.save(OUT+output);
    System.out.println("VERIFIED "+output+" air domains="+air+" receiver=(0,"+
        m.param().evaluate("rx_y")+","+m.param().evaluate("rx_height")+") m");
    ModelUtil.remove("Receiver");
  }

  public static void main(String[] unused) throws Exception {
    build("tabletop_dual_cylinder.mph","air_battery_receiver.mph",false,false);
    build("tower_4t_cube.mph","full_freshwater_needle_plate_receiver.mph",true,true);
    build("tower_4t_dual_cylinder.mph","full_freshwater_battery_receiver.mph",true,false);
    System.out.println("THREE_RECEIVER_GEOMETRIES_SAVED");
  }
}

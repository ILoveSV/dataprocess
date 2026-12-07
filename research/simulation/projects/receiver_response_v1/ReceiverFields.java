import com.comsol.model.Model;
import com.comsol.model.ModelNode;
import com.comsol.model.util.ModelUtil;
import java.util.ArrayList;
import java.util.Arrays;

public class ReceiverFields {
  static final String R="C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/";
  static final String OUT=R+"simulation/projects/receiver_response_v1/";

  static void samples(Model m,String phy,String label,double x,double y,double[] z) throws Exception {
    m.result().dataset().create("rxSample","CutPoint3D");
    m.result().dataset("rxSample").set("data","dset1");
    m.result().dataset("rxSample").set("pointx",new double[]{x});
    m.result().dataset("rxSample").set("pointy",new double[]{y});
    m.result().numerical().create("rxEval","EvalPoint");
    m.result().numerical("rxEval").set("data","rxSample");
    String[] ex={"x","y","z","real("+phy+".Ex)","real("+phy+".Ey)","real("+phy+".Ez)",
        "imag("+phy+".Ex)","imag("+phy+".Ey)","imag("+phy+".Ez)"};
    m.result().numerical("rxEval").set("expr",ex);
    for(double h:z) {
      m.result().dataset("rxSample").set("pointz",new double[]{h});
      double[][] v=m.result().numerical("rxEval").getReal();
      if(v.length!=ex.length||v[0].length!=1) throw new IllegalStateException("Wrong point count "+label+" shape "+v.length);
      String row="RX,"+label;
      for(double[] a:v) {
        if(!Double.isFinite(a[0])) throw new IllegalStateException("Invalid point "+label);
        row+=","+a[0];
      }
      System.out.println(row);
    }
    m.result().numerical().remove("rxEval");m.result().dataset().remove("rxSample");
  }

  static void vessel(String file,int[] depths) throws Exception {
    Model m=ModelUtil.load("Hull",R+"01_vessel_background/comsol/"+file+".mph");
    ModelNode c=m.component("c");
    double[] heights={0.5,1,2,4,8,12};
    for(int d:depths) {
      if(d!=20) {
        m.param().set("depth_sub",d+"[m]");
        c.selection("hullb").set("zmin",-d-3.1);
        c.selection("hullb").set("zmax",-d+3.1);
        c.geom("g").run();
        if(c.selection("hullb").entities(2).length==0) throw new IllegalStateException("Hull port missing");
        c.mesh("mesh").run();m.sol("sol1").runAll();
      }
      samples(m,"es","hull_"+file+"_"+d,0,20,heights);
    }
    ModelUtil.remove("Hull");
  }

  static void material(ModelNode c,String tag,String[] picks,String sigma,String eps) {
    c.selection().create(tag+"Sel","Union");
    c.selection(tag+"Sel").set("entitydim",3);c.selection(tag+"Sel").set("input",picks);
    c.material().create(tag,"Common");c.material(tag).selection().named(tag+"Sel");
    c.material(tag).propertyGroup("def").set("electricconductivity",sigma);
    c.material(tag).propertyGroup("def").set("relpermittivity",eps);
  }

  static void potential(ModelNode c,String id,String name,String value) {
    c.physics("ec").create(id,"ElectricPotential",2);
    c.physics("ec").feature(id).selection().named(name);
    c.physics("ec").feature(id).set("V0",value);
  }

  static void tabletopOrTower(String input,String label,boolean tower,boolean needle,boolean refined) throws Exception {
    Model m=ModelUtil.load("Source",R+"simulation/projects/tower_4t_geometry/receiver_models/"+input+".mph");
    var c=m.component("comp1");var g=c.geom("geom1");
    g.feature().remove("air");g.feature().remove("receiverSphere");
    var excluded=new ArrayList<String>();
    if(tower) excluded.addAll(Arrays.asList("towerShell","freshWater"));
    else excluded.addAll(Arrays.asList("tableTop","leg1","leg2","leg3","leg4"));
    String[] ports=needle?new String[]{"needle","plate"}:new String[]{"sourcePlus","sourceMinus"};
    if(!needle) {
      excluded.addAll(Arrays.asList("lowerShell","upperShell","collarRing"));
      // A specified test pair, not reconstructed hardware and not the battery terminals.
      for(int i=0;i<2;i++) {
        g.create(ports[i],"Sphere");
        g.feature(ports[i]).set("r","5[mm]");
        g.feature(ports[i]).set("pos",new String[]{"0",i==0?"-25[mm]":"25[mm]","can_bottom+can_base_h/2"});
        g.feature(ports[i]).set("selresult",true);g.feature(ports[i]).set("selresultshow","all");
      }
    }
    excluded.addAll(Arrays.asList(ports));
    g.create("air","Difference");
    g.feature("air").selection("input").set("airEnvelope");
    g.feature("air").selection("input2").set(excluded.toArray(new String[0]));
    g.feature("air").set("keepsubtract",true);
    g.feature("air").set("selresult",true);
    g.run();
    material(c,"ambient",new String[]{"geom1_air_dom"},"0[S/m]","1");
    if(tower) {
      material(c,"waterMat",new String[]{"geom1_freshWater_dom"},"sigma_water_nominal","80");
      material(c,"towerMat",new String[]{"geom1_towerShell_dom"},"0[S/m]","2.3");
    } else {
      material(c,"tableMat",new String[]{"geom1_tableTop_dom","geom1_leg1_dom","geom1_leg2_dom",
          "geom1_leg3_dom","geom1_leg4_dom"},"0[S/m]","3");
    }
    material(c,"deviceMat",needle?new String[]{"geom1_cubeShell_dom"}:
        new String[]{"geom1_lowerShell_dom","geom1_upperShell_dom","geom1_collarRing_dom"},"0[S/m]","2.3");
    c.selection().create("eqsDomains","Union");
    c.selection("eqsDomains").set("entitydim",3);
    var active=new ArrayList<String>();
    active.add("geom1_air_dom");
    for(String id:excluded) if(!Arrays.asList(ports).contains(id)) active.add("geom1_"+id+"_dom");
    c.selection("eqsDomains").set("input",active.toArray(new String[0]));
    c.physics().create("ec","ConductiveMedia","geom1");
    c.physics("ec").selection().named("eqsDomains");
    c.physics("ec").prop("ShapeProperty").set("order_electricpotential",1);
    potential(c,"drivePlus","geom1_"+ports[0]+"_bnd","0.5[V]");
    potential(c,"driveMinus","geom1_"+ports[1]+"_bnd","-0.5[V]");
    c.selection().create("outer","Adjacent");c.selection("outer").set("entitydim",3);
    c.selection("outer").set("outputdim",2);c.selection("outer").set("input",new String[]{"eqsDomains"});
    c.selection("outer").set("exterior",true);c.selection("outer").set("interior",false);
    c.selection().create("outerGround","Difference");c.selection("outerGround").set("entitydim",2);
    c.selection("outerGround").set("add",new String[]{"outer"});
    c.selection("outerGround").set("subtract",new String[]{"geom1_"+ports[0]+"_bnd","geom1_"+ports[1]+"_bnd"});
    c.physics("ec").create("outerZero","Ground",2);
    c.physics("ec").feature("outerZero").selection().named("outerGround");
    c.mesh().create("mesh","geom1");
    c.mesh("mesh").feature("size").set("custom",true);
    c.mesh("mesh").feature("size").set("hmax",refined?"0.55[m]":"0.75[m]");
    c.mesh("mesh").feature("size").set("hmin",refined?"3[mm]":"4[mm]");
    c.mesh("mesh").feature("size").set("hgrad",1.4);
    c.mesh("mesh").create("tet","FreeTet");
    m.study().create("std");m.study("std").create("freq","Frequency");
    m.study("std").feature("freq").set("plist","1[Hz]");
    m.study("std").run();
    samples(m,"ec",label,0,m.param().evaluate("rx_y"),new double[]{0.9});
    if(!tower) samples(m,"ec",label+"_far",0,-m.param().evaluate("device_front")-4,new double[]{0.9});
    ModelUtil.remove("Source");
  }

  public static void main(String[] args) throws Exception {
    String mode=args==null||args.length==0?"all":args[0];
    if(mode.startsWith("lab")) {
      boolean refine=mode.equals("lab_refined");
      tabletopOrTower("air_battery_receiver","tabletop_proxy",false,false,refine);
      tabletopOrTower("full_freshwater_needle_plate_receiver","tower_needle_unit",true,true,refine);
      tabletopOrTower("full_freshwater_battery_receiver","tower_proxy",true,false,refine);
    }
    else {
      vessel("fine",new int[]{20});
      vessel("wide",new int[]{20,10,15,25,30,40});
    }
    System.out.println("RECEIVER_FIELDS_DONE");
  }
}

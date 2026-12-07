import com.comsol.model.GeomFeature;
import com.comsol.model.GeomSequence;
import com.comsol.model.Model;
import com.comsol.model.ModelNode;
import com.comsol.model.util.ModelUtil;

public class TabletopGeometry {
  private static final String OUT = "C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/simulation/projects/tower_4t_geometry";
  private static final double[] TOP={0.70,0.60,0.47};
  private static final double[] LEGS={0.24,0.27,0.30};

  private static Model build(boolean square,boolean preview) {
    Model m=ModelUtil.create("Tabletop");
    Tower4tGeometry.deviceParameters(m);
    for(String[] p:new String[][]{
        {"table_h","0.80[m]","Assumed tabletop elevation"},
        {"table_x","0.90[m]","Assumed tabletop width"},
        {"table_y","0.55[m]","Assumed tabletop depth"},
        {"table_t","0.03[m]","Assumed tabletop thickness"},
        {"leg_w","0.04[m]","Square table leg cross-section"},
        {"leg_inset","0.04[m]","Inset from tabletop edges to leg"},
        {"mount_z",square?"table_h+box_side/2":"table_h+(can_base_h+can_upper_h)/2",
            "Device center with base on the tabletop"},
        {"rx_distance","2[m]","Horizontal distance from device front edge"},
        {"rx_height","0.90[m]","Provisional receiver height above floor"},
        {"device_front",square?"box_side/2":"can_base_r+2[mm]","Front-most device envelope from centerline"},
        {"rx_y","-device_front-rx_distance","Receiver on front centerline"}})
      m.param().set(p[0],p[1],p[2]);

    m.component().create("comp1",true);
    GeomSequence g=m.component("comp1").geom().create("geom1",3);
    g.lengthUnit("m");
    Tower4tGeometry.color(Tower4tGeometry.block(g,"tableTop","Tabletop",
        new String[]{"table_x","table_y","table_t"},
        new String[]{"-table_x/2","-table_y/2","table_h-table_t"}),TOP);
    int n=0;
    for(String x:new String[]{"-table_x/2+leg_inset","table_x/2-leg_inset-leg_w"}) {
      for(String y:new String[]{"-table_y/2+leg_inset","table_y/2-leg_inset-leg_w"}) {
        Tower4tGeometry.color(Tower4tGeometry.block(g,"leg"+(++n),"Table leg "+n,
            new String[]{"leg_w","leg_w","table_h-table_t"},new String[]{x,y,"0"}),LEGS);
      }
    }
    if(square) Tower4tGeometry.cube(g,preview); else Tower4tGeometry.can(g);

    GeomFeature rx=Tower4tGeometry.shape(g,"rx","Point","Receiver: 2 m from device front edge");
    rx.set("p",new String[]{"0","rx_y","rx_height"});
    rx.set("selresult",true);
    if(preview) {
      GeomFeature marker=Tower4tGeometry.shape(g,"marker","Sphere","Receiver marker (preview only)");
      marker.set("r","35[mm]");
      marker.set("pos",new String[]{"0","rx_y","rx_height"});
      Tower4tGeometry.color(marker,new double[]{0.87,0.20,0.10});
    }

    g.run();
    ModelNode c=m.component("comp1");
    var cam=c.view(c.view().tags()[0]).camera();
    cam.set("projection","orthographic");
    cam.set("position",new double[]{5.3,-5.8,3.35});
    cam.set("target",new double[]{0,-0.97,0.66});
    cam.set("up",new double[]{0,0,1});
    cam.set("orthoscale",3.5);
    return m;
  }

  public static void main(String[] args) throws Exception {
    for(boolean square:new boolean[]{true,false}) {
      String slug=square?"cube":"dual_cylinder";
      String filename="tabletop_"+slug+".mph";
      Model m=build(square,false);
      m.modelPath(OUT); m.label(filename);
      m.title(square?"Tabletop air scene - sealed cube":"Tabletop air scene - dual-cylinder casing");
      m.description("Geometry only, placed on a table in unbounded ambient air. No modeled air volume, no physics.");
      Tower4tGeometry.verifyGeometry(m,square
          ?new String[]{"tableTop","leg1","leg2","leg3","leg4","cubeShell","needle","plate"}
          :new String[]{"tableTop","leg1","leg2","leg3","leg4","lowerShell","upperShell","collarRing"});
      double z=m.param().evaluate(square?"mount_z-box_side/2":"can_bottom");
      double table=m.param().evaluate("table_h");
      if(Math.abs(table-z)>1e-10) throw new IllegalStateException("Device base must sit on the tabletop");
      System.out.println("VERIFIED "+filename+": base z="+z+" m, receiver=(0,"
          +m.param().evaluate("rx_y")+","+m.param().evaluate("rx_height")+") m");
      m.save(OUT+"/"+filename);
      ModelUtil.remove("Tabletop");

      Model view=build(square,true);
      Tower4tGeometry.exportImage(view.component("comp1"),OUT+"/tabletop_"+slug+"_scene.png","1500");
      ModelUtil.remove("Tabletop");
    }
    System.out.println("TWO_TABLETOP_GEOMETRIES_SAVED");
  }
}

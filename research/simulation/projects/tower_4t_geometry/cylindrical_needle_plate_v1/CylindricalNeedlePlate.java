import com.comsol.model.GeomFeature;
import com.comsol.model.GeomSequence;
import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
import java.util.ArrayList;
import java.util.Arrays;

public class CylindricalNeedlePlate {
  static final String OUT="C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/simulation/projects/tower_4t_geometry/cylindrical_needle_plate_v1/";
  static final double[] SHELL={.91,.87,.70}, DARK={.23,.25,.27}, ALLOY={.58,.66,.74}, PIN={.78,.40,.19};

  static GeomFeature cylinder(GeomSequence g,String tag,String r,String h,String x,String y,String z) {
    var f=Tower4tGeometry.shape(g,tag,"Cylinder",tag);
    f.set("r",r); f.set("h",h); f.set("pos",new String[]{x,y,z});
    return f;
  }

  static GeomFeature cylinder(GeomSequence g,String tag,String r,String h,String z) {
    return cylinder(g,tag,r,h,"0","0",z);
  }

  static void block(GeomSequence g,String tag,String a,String b,String h,String x,String y,String z) {
    Tower4tGeometry.block(g,tag,tag,new String[]{a,b,h},new String[]{x,y,z});
  }

  static void finish(GeomSequence g,String tag,String label,String blank,double[] color,String... tools) {
    if(tools.length==0) {
      Tower4tGeometry.color(g.feature(blank),color);
      g.feature(blank).label(label);
      return;
    }
    var f=Tower4tGeometry.shape(g,tag,"Difference",label);
    f.selection("input").set(blank); f.selection("input2").set(tools);
    Tower4tGeometry.color(f,color);
  }

  static void housing(GeomSequence g,boolean section) {
    shell(g,"wideShell","Wide cylindrical shell","can_base_r","can_base_h-cap_wide-joint_h/2","cap_wide",section);
    shell(g,"narrowShell","Narrow cylindrical shell","can_upper_r","can_upper_h-joint_h/2-cap_narrow","can_base_h+joint_h/2",section);
    disc(g,"wideCap","Wide end cover","can_base_r","cap_wide","0",ALLOY,section);
    disc(g,"joint","Dark middle flange","can_base_r+2[mm]","joint_h","can_base_h-joint_h/2",DARK,section);
    disc(g,"narrowCap","Narrow end cover","can_upper_r","cap_narrow","total_h-cap_narrow",DARK,section);
  }

  static void disc(GeomSequence g,String tag,String label,String r,String h,String z,double[] color,boolean section) {
    cylinder(g,section?tag+"Blank":tag,r,h,z);
    if(section) {
      cut(g,tag+"Cut");
      finish(g,tag,label,tag+"Blank",color,tag+"Cut");
    } else finish(g,tag,label,tag,color);
  }

  static void shell(GeomSequence g,String tag,String label,String r,String h,String z,boolean section) {
    cylinder(g,tag+"Blank",r,h,z);
    cylinder(g,tag+"Void",r+"-can_wall","("+h+")+2[mm]","("+z+")-1[mm]");
    if(section) {
      cut(g,tag+"Cut");
      finish(g,tag,label,tag+"Blank",SHELL,tag+"Void",tag+"Cut");
    } else finish(g,tag,label,tag+"Blank",SHELL,tag+"Void");
  }

  static void cut(GeomSequence g,String tag) {
    block(g,tag,"0.4[m]","0.2[m]","total_h+20[mm]","-0.2[m]","-0.2[m]","-10[mm]");
  }

  static void electrodes(GeomSequence g,boolean onlyPlate) {
    block(g,"plateBlank","plate_w","plate_l","plate_t","-plate_w/2","-plate_l/2","plate_z");
    block(g,"plateNotch","notch_w+1[mm]","notch_l+1[mm]","plate_t+2[mm]",
          "plate_w/2-notch_w","plate_l/2-notch_l","plate_z-1[mm]");
    var tools=new ArrayList<String>(); tools.add("plateNotch");
    for(int row=0;row<13;row++) for(int col=0;col<16;col++) {
      if(row>=10 && col>=13) continue;
      String tag="hole"+row+"_"+col;
      cylinder(g,tag,"hole_d/2","plate_t+2[mm]","("+(col-7.5)+")*pitch_x","("+(row-6)+")*pitch_y","plate_z-1[mm]");
      tools.add(tag);
    }
    finish(g,"plate","Perforated metal plate with corner notch","plateBlank",ALLOY,tools.toArray(new String[0]));
    if(onlyPlate) return;
    Tower4tGeometry.color(cylinder(g,"plateMount","7[mm]","stand_off","plate_z+plate_t"),DARK);
    Tower4tGeometry.color(cylinder(g,"needleHolder","7[mm]","holder_length","tip_z-tip_length-stem_length-holder_length"),DARK);
    cylinder(g,"needleStem","stem_r","stem_length","tip_z-tip_length-stem_length");
    var tip=Tower4tGeometry.shape(g,"tip","Cone","Illustrative needle tip");
    tip.set("specifytop","radius"); tip.set("r","stem_r"); tip.set("rtop","0");
    tip.set("h","tip_length"); tip.set("pos",new String[]{"0","0","tip_z-tip_length"});
    var needle=Tower4tGeometry.shape(g,"needle","Union","Needle electrode");
    needle.selection("input").set("needleStem","tip"); needle.set("intbnd",false);
    Tower4tGeometry.color(needle,PIN);
  }

  static Model build(boolean section,boolean onlyPlate) {
    Model m=ModelUtil.create("Device");
    m.title("2026-12-10 dual-cylinder needle-plate device");
    m.description("Geometry only. Outside envelope reused from the earlier device. Internal placement and unmeasured dimensions are provisional. No voltage, materials, mesh, or discharge study.");
    m.component().create("comp1",true);
    var c=m.component("comp1"); c.geom().create("geom1",3);
    var g=c.geom("geom1"); g.lengthUnit("mm");
    m.param().set("mount_z","245[mm]"); Tower4tGeometry.deviceParameters(m);
    for(String[] row:new String[][]{
      {"total_h","can_base_h+can_upper_h","Reused envelope length"},
      {"cap_wide","7[mm]","Provisional broad cover"},{"cap_narrow","12[mm]","Provisional narrow cover"},
      {"joint_h","18[mm]","Reused flange height"}, {"plate_w","48.17[mm]","Caliper photo d189ea71"},
      {"plate_l","42.23[mm]","Caliper photo b7dca58b"}, {"plate_t","1.5[mm]","Provisional thickness"},
      {"notch_l","9[mm]","Approximate corner notch; photo 302f2487"},
      {"notch_w","9[mm]","Approximate notch width from photo"},
      {"hole_d","2.2[mm]","Caliper photo 9ef6d160, interpreted as approximate hole diameter"},
      {"pitch_x","2.95[mm]","Photo-estimated grid pitch"},{"pitch_y","3.05[mm]","Photo-estimated grid pitch"},
      {"stand_off","5[mm]","Provisional plate support"},{"holder_length","22[mm]","Provisional holder geometry"},
      {"stem_r","0.8[mm]","Illustrative needle shank radius"},{"stem_length","8[mm]","Illustrative visible shank"},
      {"tip_length","4[mm]","Illustrative conical point"},
      {"needle_gap","150[mm]","Provisional axial separation, not confirmed by a reference-to-reference measurement"},
      {"plate_z","total_h-cap_narrow-stand_off-plate_t","Provisional perforated plate, narrow-end cover side"},
      {"tip_z","plate_z-needle_gap","Needle points along +z at metal plate reference plane"}})
      m.param().set(row[0],row[1],row[2]);
    if(!onlyPlate) housing(g,section);
    electrodes(g,onlyPlate);
    g.run();
    return m;
  }

  static void verify(Model m) {
    var c=m.component("comp1");
    int[] a=c.selection("geom1_needle_dom").entities(3), b=c.selection("geom1_plate_dom").entities(3);
    if(a.length!=1 || b.length!=1 || a[0]==b[0]) throw new IllegalStateException("Electrode domain count");
    for(String tag:new String[]{"wideShell","narrowShell","wideCap","joint","narrowCap","plateMount","needleHolder"})
      if(c.selection("geom1_"+tag+"_dom").entities(3).length!=1) throw new IllegalStateException(tag);
    if(m.param().evaluate("needle_gap")<=0 || m.param().evaluate("tip_z-tip_length-stem_length-holder_length")<=m.param().evaluate("can_base_h+joint_h/2")
        || m.param().evaluate("sqrt(plate_w^2+plate_l^2)/2")>=m.param().evaluate("can_upper_r-can_wall")
        || c.physics().tags().length!=0 || m.study().tags().length!=0) throw new IllegalStateException("Clearance or physics audit");
    System.out.println("GEOMETRY_OK needle="+Arrays.toString(a)+" plate="+Arrays.toString(b)+" gap_m="+m.param().evaluate("needle_gap"));
  }

  static void preview(Model m,String file,boolean plate,boolean section) throws Exception {
    var c=m.component("comp1");
    var camera=c.view(c.view().tags()[0]).camera();
    double z=plate?m.param().evaluate("plate_z")*1000:245;
    camera.set("projection","orthographic");
    camera.set("position",plate?new double[]{8,-12,z+140}:new double[]{170,-940,section?-90:430});
    camera.set("target",new double[]{0,0,z});
    camera.set("up",plate?new double[]{0,1,0}:new double[]{0,0,1});
    camera.set("orthoscale",plate?80:890);
    Tower4tGeometry.exportImage(c,OUT+file,plate?"980":"1000");
  }

  public static void main(String[] args) throws Exception {
    Model m=build(false,false);
    verify(m);
    m.label("cylindrical_needle_plate_v1.mph");
    preview(m,"device_exterior.png",false,false);
    m.save(OUT+m.label());
    ModelUtil.remove("Device");
    Model section=build(true,false);
    preview(section,"device_cutaway.png",false,true);
    ModelUtil.remove("Device");
    Model plate=build(false,true);
    preview(plate,"perforated_plate.png",true,false);
    ModelUtil.remove("Device");
    System.out.println("CYLINDRICAL_NEEDLE_PLATE_DONE");
  }
}

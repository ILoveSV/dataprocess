import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
import java.util.Arrays;
public class RollViews {
 static void pipe(int f)throws Exception{
 Model m=ModelUtil.load("P",Pump180.root+"models/water_loop_streaming_potential_v7_solved.mph");
 if(f!=50){m.param().set("flow_rate","3.78[m^3/h]");m.study("std1").run();m.save(Pump180.out+"pipe30.mph");}
 double[][] p=new double[3][211*71];
 for(int i=0;i<p[0].length;i++){p[0][i]=.00001+2.79998*(i%211)/210;p[1][i]=-.01995+.0399*(i/211)/70;}
 Pump180.dump(m,"pipe"+f,"dset1",new String[]{"spf.U","p","V","ec.normE","u","v"},p);
     m.result().numerical().create("avgIn", "AvSurface");
    m.result().numerical("avgIn").set("data", "dset1");
    m.result().numerical("avgIn").selection().set(1);
    m.result().numerical("avgIn").set("expr", new String[] {"p", "V"});
    m.result().numerical().create("avgOut", "AvSurface");
    m.result().numerical("avgOut").set("data", "dset1");
    m.result().numerical("avgOut").selection().set(6);
    m.result().numerical("avgOut").set("expr", new String[] {"p", "V"});
 for(String t:new String[]{"avgIn","avgOut"})System.out.println("PIPE,"+f+","+t+","+Arrays.deepToString(m.result().numerical(t).getReal()));
 ModelUtil.remove("P");
 }
  static void image(Model m, String plot, String path, double[] pos, double[] target, double scale) throws Exception {
    String view="view_"+plot;
    if(!Arrays.asList(m.component("c").view().tags()).contains(view))m.component("c").view().create(view,3);
    m.component("c").view(view).camera().set("projection","orthographic");
    m.component("c").view(view).camera().set("position",pos);
    m.component("c").view(view).camera().set("target",target);
    m.component("c").view(view).camera().set("up",new double[]{0,0,1});
    m.component("c").view(view).camera().set("orthoscale",scale);
    m.component("c").view(view).set("showgrid",false);
    m.result(plot).set("view",view);
    m.result(plot).run();
    String itag="newimg"+plot;
    m.result().export().create(itag,"Image3D");
    m.result().export(itag).set("plotgroup",plot);
    m.result().export(itag).set("pngfilename",path);
    m.result().export(itag).set("size","manualweb");
    m.result().export(itag).set("width",1800);
    m.result().export(itag).set("height",1100);
    m.result().export(itag).set("zoomextents",false);
    m.result().export(itag).set("options3d",true);
    m.result().export(itag).set("legend3d","off");
    m.result().export(itag).set("title3d","off");
    m.result().export(itag).run();
  }
 public static void main(String[] args)throws Exception{
  pipe(50);pipe(30);
 Model m=ModelUtil.load("h",Pump180.root+"projects/receiver_response_v1/iccp_air_paired_ref_base.mph");
 var g=m.result("hullpotential");
 var a=g.feature("surf");a.set("expr","1");a.set("coloring","uniform");a.set("color","custom");a.set("customcolor",new double[]{.37,.58,.74});
 g.set("showlegends",false);g.set("titletype","none");
 for(String key:new String[]{"wetprop","wetshield1","wetshield2","wetshield3","wetshield4"}){
 g.create(key,"Surface");var b=g.feature(key);b.create("sel","Selection");b.feature("sel").selection().set(m.component("c").selection(key).entities(2));b.set("expr","1");b.set("coloring","uniform");b.set("color",key.equals("wetprop")?"yellow":"gray");
 }
 image(m,"hullpotential",Pump180.out+"sub3d.png",new double[]{-62,-125,45},new double[]{0,0,-20},57);
 }
}

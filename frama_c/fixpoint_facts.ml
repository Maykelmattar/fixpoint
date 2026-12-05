(* Dumps what Eva proved about a program as JSON lines, one fact per line.

   Every fact holds for all executions from the analysed entry point (Eva
   over-approximates), so none needs running the code. Fact kinds:
   - function:  definition site, whether Eva reached it, its callers
   - statement: kind, CIL text, reachability, how often Eva iterated it
   - value:     possible values of each scalar lvalue a statement reads or
                writes, before it (and after it, for written lvalues)
   - address:   possible targets of each memory access ( *p, t[i], p->f )
   - condition: whether an if/switch condition can be true / false
   - loop:      iterations, unrolling and widenings Eva needed at the loop
   - dependencies: per function, From's functional dependencies (which inputs
                each output may depend on) and Inout's external inputs/outputs

   Load with -load-module=eva,<this>.cmxs -fixpoint-facts <file>; Eva is
   computed first if the session has no results yet. *)

open Frama_c_kernel
open Cil_types

module Self = Plugin.Register (struct
    let name = "fixpoint"
    let shortname = "fixpoint"
    let help = "dumps Eva's results as JSON lines for training data"
  end)

module Output = Self.String (struct
    let option_name = "-fixpoint-facts"
    let default = ""
    let arg_name = "file"
    let help = "write the facts to <file>, one JSON object per line"
  end)

let to_string pp x = Format.asprintf "%a" pp x

let location loc =
  let pos = fst loc in
  [ "file", `String (Filepath.to_string_rel pos.Filepath.pos_path);
    "line", `Int pos.Filepath.pos_lnum ]

let stmt_kind stmt =
  match stmt.skind with
  | Instr (Set _) -> "assign"
  | Instr (Call _) -> "call"
  | Instr (Local_init _) -> "local_init"
  | Instr _ -> "instr"
  | Return _ -> "return"
  | If _ -> "if"
  | Switch _ -> "switch"
  | Loop _ -> "loop"
  | Goto _ | Break _ | Continue _ -> "jump"
  | Block _ | UnspecifiedSequence _ -> "block"
  | TryCatch _ | TryFinally _ | TryExcept _ | Throw _ -> "exception"

(* The CIL text of what the statement itself does, without nested blocks. *)
let stmt_text stmt =
  let text = match stmt.skind with
    | Instr i -> to_string Printer.pp_instr i
    | If (e, _, _, _) -> "if (" ^ to_string Printer.pp_exp e ^ ")"
    | Switch (e, _, _, _) -> "switch (" ^ to_string Printer.pp_exp e ^ ")"
    | Return (Some e, _) -> "return " ^ to_string Printer.pp_exp e ^ ";"
    | Return (None, _) -> "return;"
    | _ -> ""
  in
  if String.length text > 300 then String.sub text 0 300 ^ "..." else text

class collect_lvals acc = object
  inherit Visitor.frama_c_inplace
  method! vlval lv = acc := lv :: !acc; Cil.DoChildren
end

(* Lvalues the statement itself reads or writes. *)
let stmt_lvals stmt =
  let acc = ref [] in
  let visitor = new collect_lvals acc in
  (match stmt.skind with
   | Instr i -> ignore (Visitor.visitFramacInstr visitor i)
   | If (e, _, _, _) | Switch (e, _, _, _) | Return (Some e, _) ->
     ignore (Visitor.visitFramacExpr visitor e)
   | _ -> ());
  let scalar lv = Ast_types.is_scalar (Cil.typeOfLval lv) in
  let seen = Hashtbl.create 8 in
  List.filter (fun lv ->
      let key = to_string Printer.pp_lval lv in
      if Hashtbl.mem seen key || not (scalar lv) then false
      else (Hashtbl.add seen key (); true))
    (List.rev !acc)

let written_lvals stmt =
  match stmt.skind with
  | Instr (Set (lv, _, _)) | Instr (Call (Some lv, _, _, _)) -> [ lv ]
  | Instr (Local_init (vi, _, _)) -> [ Cil.var vi ]
  | _ -> []

let is_memory_access (host, offset) =
  let rec indexed = function
    | NoOffset -> false
    | Index _ -> true
    | Field (_, o) -> indexed o
  in
  match host with Mem _ -> true | Var _ -> indexed offset

let value_fact base stmt lv when_ request =
  let evaluation = Eva.Results.eval_lval lv request in
  let value = Eva.Results.as_cvalue_or_uninitialized evaluation in
  `Assoc (base @ [
      "fact", `String "value";
      "lval", `String (to_string Printer.pp_lval lv);
      "type", `String (to_string Printer.pp_typ (Cil.typeOfLval lv));
      "when", `String when_;
      "value", `String (to_string Cvalue.V_Or_Uninitialized.pretty value);
      "initialized", `Bool (Eva.Results.is_initialized evaluation);
      "singleton", `Bool (Eva.Results.is_singleton evaluation);
      "sid", `Int stmt.sid ])

let address_fact base stmt lv =
  let location = Eva.Results.(before stmt |> eval_address lv |> as_location) in
  `Assoc (base @ [
      "fact", `String "address";
      "lval", `String (to_string Printer.pp_lval lv);
      "targets", `String (to_string Locations.pretty location);
      "sid", `Int stmt.sid ])

let stmt_facts emit kf stmt =
  let fname = Kernel_function.get_name kf in
  let loc = Cil_datatype.Stmt.loc stmt in
  let base = ("tool", `String "eva") :: ("function", `String fname) :: location loc in
  let reachable = Eva.Results.is_reachable stmt in
  let kind = stmt_kind stmt in
  if kind <> "block" then
    emit (`Assoc (base @ [
        "fact", `String "statement";
        "sid", `Int stmt.sid;
        "kind", `String kind;
        "text", `String (stmt_text stmt);
        "reachable", `Bool reachable;
        "iterations", `Int (Eva.Statistics.(get iterations stmt)) ]));
  if reachable then begin
    (match stmt.skind with
     | If (e, _, _, _) ->
       let can_true, can_false = Eva.Results.condition_truth_value stmt in
       emit (`Assoc (base @ [
           "fact", `String "condition";
           "sid", `Int stmt.sid;
           "cond", `String (to_string Printer.pp_exp e);
           "can_be_true", `Bool can_true;
           "can_be_false", `Bool can_false ]))
     | Loop _ ->
       emit (`Assoc (base @ [
           "fact", `String "loop";
           "sid", `Int stmt.sid;
           "iterations", `Int (Eva.Statistics.(get iterations stmt));
           "max_unrolling", `Int (Eva.Statistics.(get max_unrolling stmt));
           "max_widenings", `Int (Eva.Statistics.(get max_widenings stmt)) ]))
     | _ -> ());
    let before = Eva.Results.before stmt in
    List.iter (fun lv ->
        emit (value_fact base stmt lv "before" before);
        if is_memory_access lv then emit (address_fact base stmt lv))
      (stmt_lvals stmt);
    let after = Eva.Results.after stmt in
    if not (Eva.Results.is_empty after) then
      List.iter (fun lv ->
          if Ast_types.is_scalar (Cil.typeOfLval lv) then
            emit (value_fact base stmt lv "after" after))
        (written_lvals stmt)
  end

let function_facts emit kf =
  match Kernel_function.get_definition kf with
  | exception Kernel_function.No_Definition -> ()
  | fundec ->
    let callers = List.map Kernel_function.get_name (Eva.Results.callers kf) in
    emit (`Assoc ([
        "tool", `String "eva";
        "fact", `String "function";
        "function", `String (Kernel_function.get_name kf) ]
        @ location (Kernel_function.get_location kf) @ [
          "called", `Bool (Eva.Results.is_called kf);
          "callers", `List (List.map (fun c -> `String c) callers) ]));
    if Eva.Results.is_called kf then begin
      if not (From.is_computed kf) then From.compute kf;
      let zone z = `String (to_string Locations.Zone.pretty z) in
      emit (`Assoc ([
          "tool", `String "from";
          "fact", `String "dependencies";
          "function", `String (Kernel_function.get_name kf) ]
          @ location (Kernel_function.get_location kf) @ [
            "dependencies", `String (to_string From.pretty kf);
            "inputs", zone (Inout.kf_external_inputs kf);
            "outputs", zone (Inout.kf_external_outputs kf) ]));
      List.iter (stmt_facts emit kf) fundec.sallstmts
    end

let dump file =
  let channel = open_out file in
  let count = ref 0 in
  let emit json =
    Yojson.Safe.to_channel channel json;
    output_char channel '\n';
    incr count
  in
  Globals.Functions.iter (function_facts emit);
  close_out channel;
  Self.feedback "wrote %d facts to %s" !count file

(* Boot.Main.extend runs again after each -then; the facts are written once. *)
let dumped = ref false

let main () =
  let file = Output.get () in
  if file <> "" && not !dumped then begin
    if not (Eva.Analysis.is_computed ()) then Eva.Analysis.compute ();
    dump file;
    dumped := true
  end

let () = Boot.Main.extend main

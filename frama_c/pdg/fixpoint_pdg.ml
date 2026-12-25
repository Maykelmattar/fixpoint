(* Dumps Frama-C's program dependence graph as JSON lines, one statement per line.

   For each statement of a function Eva reached, the statements it directly
   depends on:
   - data: a value it reads may come from that statement's write;
   - ctrl: whether it runs is decided by that statement (a condition, a loop,
           a jump);
   - addr: an address it uses (a pointer, an index) may come from that write;
   - prog_data: the data dependencies through the program's own memory. Frama-C's
           libc keeps hidden state (stdout, errno, the allocator), so two printf
           calls are data dependent through stdout: sound, but not a fact about the
           program. A data dependency is kept here when its statement defines part
           of what this statement reads (Inout) outside libc's variables.
   Only dependencies on source statements are kept: nodes without a statement
   (declarations, inputs, the entry) and CIL's block statements are left out.
   The graph is built on Eva's results, so
   it is sound for the analysed entry point: a dependence that can occur on
   some execution is never missing.

   Load with -load-module=eva,pdg,inout,<this>.cmxs -fixpoint-pdg <file>. Kept apart
   from fixpoint_facts so that the Phase 2 facts stay as they were built. *)

open Frama_c_kernel
open Cil_types
open Pdg_types

module Self = Plugin.Register (struct
    let name = "fixpoint-pdg"
    let shortname = "fixpoint-pdg"
    let help = "dumps the program dependence graph as JSON lines for training data"
  end)

module Output = Self.String (struct
    let option_name = "-fixpoint-pdg"
    let default = ""
    let arg_name = "file"
    let help = "write the dependencies to <file>, one JSON object per line"
  end)

let line stmt = (fst (Cil_datatype.Stmt.loc stmt)).Filepath.pos_lnum

(* The source statements behind a list of nodes, each once. A block (CIL wraps a loop body in one, on the body's
   first line) is not a source statement: what depends on it depends on the loop's test, which is listed too. *)
let stmts nodes =
  let seen = Hashtbl.create 8 in
  List.iter (fun node ->
      match PdgTypes.Node.stmt node with
      | Some { skind = Block _ | UnspecifiedSequence _; _ } | None -> ()
      | Some s -> Hashtbl.replace seen s.sid s) nodes;
  let found = Hashtbl.fold (fun _ s acc -> s :: acc) seen [] in
  List.sort (fun a b -> compare a.sid b.sid) found

let deps field found = [ field, `List (List.map (fun s -> `List [ `Int s.sid; `Int (line s) ]) found) ]

(* What a statement reads outside libc's variables. A condition's statement reads only its expression: Inout's
   inputs of an if or a switch also cover its branches. *)
let program_reads stmt =
  let read = match stmt.skind with
    | If (e, _, _, _) | Switch (e, _, _, _) | Return (Some e, _) -> Inout.expr_inputs stmt e
    | _ -> Inout.stmt_inputs stmt
  in
  Locations.Zone.filter_base (fun base ->
      match Base.to_varinfo base with
      | vi -> not (Cil.is_in_libc vi.vattr)
      | exception Base.Not_a_C_variable -> true) read

(* The data dependencies of [stmt] that define part of what it reads in the program's own memory. Intersected
   with [data], so a statement defining only an address [stmt] uses stays in [addr]. *)
let program_data pdg stmt data =
  let zone = program_reads stmt in
  if Locations.Zone.(equal zone bottom) then []
  else
    let defining, _undef = Pdg.Api.find_location_nodes_at_stmt pdg stmt ~before:true zone in
    let defs = stmts (List.map fst defining) in
    List.filter (fun s -> List.exists (fun d -> d.sid = s.sid) defs) data

let stmt_fact emit kf pdg stmt =
  match stmt.skind with
  | Block _ | UnspecifiedSequence _ -> ()
  | _ ->
    match Pdg.Api.find_simple_stmt_nodes pdg stmt with
    | exception Not_found -> ()  (* unreachable *)
    | [] -> ()
    | nodes ->
      let gather f = List.concat_map (f pdg) nodes in
      let self s = s.sid = stmt.sid in
      let drop_self = List.filter (fun s -> not (self s)) in
      let pos = fst (Cil_datatype.Stmt.loc stmt) in
      let data = drop_self (stmts (gather Pdg.Api.direct_data_dpds)) in
      emit (`Assoc ([
          "tool", `String "pdg";
          "fact", `String "dependence";
          "function", `String (Kernel_function.get_name kf);
          "file", `String (Filepath.to_string_rel pos.Filepath.pos_path);
          "line", `Int pos.Filepath.pos_lnum;
          "sid", `Int stmt.sid ]
          @ deps "data" data
          @ deps "prog_data" (program_data pdg stmt data)
          @ deps "ctrl" (drop_self (stmts (gather Pdg.Api.direct_ctrl_dpds)))
          @ deps "addr" (drop_self (stmts (gather Pdg.Api.direct_addr_dpds)))))

let function_facts emit kf =
  match Kernel_function.get_definition kf with
  | exception Kernel_function.No_Definition -> ()
  | fundec ->
    if Eva.Results.is_called kf then begin
      let pdg = Pdg.Api.get kf in
      if PdgTypes.Pdg.is_top pdg || PdgTypes.Pdg.is_bottom pdg then
        emit (`Assoc [ "tool", `String "pdg"; "fact", `String "pdg_unavailable";
                       "function", `String (Kernel_function.get_name kf);
                       "top", `Bool (PdgTypes.Pdg.is_top pdg) ])
      else List.iter (stmt_fact emit kf pdg) fundec.sallstmts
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

let dumped = ref false

let main () =
  let file = Output.get () in
  if file <> "" && not !dumped then begin
    if not (Eva.Analysis.is_computed ()) then Eva.Analysis.compute ();
    dump file;
    dumped := true
  end

let () = Boot.Main.extend main
